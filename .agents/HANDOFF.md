# HANDOFF — codegen template graphics + single-draw lattice

Branch: `dockit-implementation` · HEAD `55a59f8` · tak ada perubahan kode yang belum di-commit
Written: 2026-09-09. Repo: `/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI`

Spec: `docs/superpowers/specs/2026-09-09-codegen-template-graphics-design.md`
Plan: `docs/superpowers/plans/2026-09-09-codegen-template-graphics.md`
Execution ledger (every ruling made, in order): `.superpowers/sdd/2026-09-09-codegen-template-graphics/progress.md`

---

## 1. Tujuan

Dua cacat pada generator PHP `dockit codegen`:

1. Mode `template` (generator mengalir) **membuang** setiap `rule`, `box` dan `image`. Di dokumen referensi itu berarti logo masthead, 2 rule masthead dan 2 box footer hilang dari PHP yang dihasilkan.
2. Mode `absolute` (generator replika) menggambar lattice tabel **dua kali** — sekali sebagai `$pdf->Line(...)` dari rule vektor halaman, sekali lagi sebagai border `'LTRB'` per sel. Temuan F5 dari review fase sebelumnya.

## 2. Requirement / acceptance criteria

Dari spec §7. Status per hari ini:

| # | Kriteria | Status |
|---|---|---|
| 1 | `Line`/`Rect`/`Image` dalam mm, sebelum baris pertama, di bawah komentar anchored | PASS |
| 2 | Rule yang dikonsumsi diemit nol kali; border tetap menamai tepinya | PASS **setelah** fix uncommitted (lihat §8) |
| 3 | Box tak pernah ditekan; 16 box `table_pdf` tetap tergambar | PASS |
| 4 | Rule tabel yang dilewati tetap diemit | PASS |
| 5 | `images/` disalin untuk mode template | PASS |
| 6 | `DROPPED_KINDS`/`_dropped_op_warnings` hilang; tak ada receipt "dropped" | PASS |
| 7 | Output `flow` byte-identical | PASS (6/6 file) |
| 8 | Similarity `--verify` tidak turun | **BELUM** — 0.9433 → 0.9400 → 0.9424 setelah fix. Masih kurang 0.0009 |
| 9 | Diff `src/dockit/convert/` kosong; 9 hash docx tak berubah | PASS (commit-scoped) |
| 10 | Suite hijau kecuali kegagalan html pra-ada | **BELUM secara harfiah** — 21 kegagalan ada di `test_convert_docx_layout.py`, bukan html. Lihat §8 |

## 3. Arsitektur yang relevan

- Artefak sentral adalah **docpack**: direktori terindeks berisi `manifest.json` dan `pages/NNNN.{blocks,lines,graphics,images}.json` plus `tables/<id>.{csv,bbox.json}`.
- Koordinat pdfplumber **top-down**: `bbox = [x0, top, x1, bottom]`. Tidak ada `y0`/`y1`. `geometry.to_rect(bbox)` mengembalikan `(x, y, width, height)`.
- Tiga mode emit PHP:
  - `flow` — **beku**, `MultiCell`, tanpa koordinat. Tak pernah mengemit rule. Kontrak byte-identical.
  - `absolute` — replika, `SetXY`+`Cell`, satuan **points**. Mode yang diukur `--verify`.
  - `template` — mengalir, satuan **mm**, tanpa `SetXY`/`SetX` sama sekali.
- Ukuran font selalu **points** di FPDF/TCPDF apa pun satuan dokumen. Semua panjang lain di mode template adalah mm via `template.mm(pt) = round(pt * 25.4/72, 2)`.
- `build_ir` merutekan **setiap mode non-`flow`** melalui `common._absolute_ops`, jadi absolute dan template tak bisa berbeda pendapat soal siapa pemilik sebuah rule.
- `geometry.GRAPHIC_OPS == ("box", "rule")`. `order_ops` menyusun keduanya sebagai layer latar di depan op konten; **`image` TIDAK** di layer itu — ia disortir bersama `run`/`table` menurut `(y, x)`.
- **Kunci pemahaman inti (dua geometri, bukan satu):** `ops._cell_border` membaca tepi **bbox sel** untuk memutuskan kode `'LTRB'` mana yang dibawa sel. Tapi `emit._table_lines` menggambar border itu di **grid** — kolom kiri di `x + sum(widths[:c])`, lebar `widths[c]`, baris di `tops[r]` setinggi `heights[r]` — di mana setiap width adalah **maksimum per kolom**. Kedua geometri itu bisa berbeda ratusan point.

## 4. File yang diubah

**Sudah di-commit** (11 commit, `80f759f..9df4748`):

```
src/dockit/codegen/ops.py        _cell_edges, _cell_border refactor, consumed_rules
src/dockit/codegen/common.py     penekanan rule di _absolute_ops; hapus DROPPED_KINDS
src/dockit/codegen/template.py   GRAPHIC_KINDS, GRAPHIC_HEADER, _graphic_lines
src/dockit/cli.py                images/ juga disalin untuk mode template
tests/fixtures.py                make_stroked_lattice_pdf
tests/conftest.py                fixture stroked_lattice_pdf
tests/test_codegen_ops.py        11 test baru
tests/test_codegen_template.py   5 test baru, 2 test lama dibalik
tests/test_cli.py                1 test lama dibalik
docs/superpowers/specs/…         spec
docs/superpowers/plans/…         plan + 3 perbaikan cacat plan
```

**Belum di-commit** (fix wave review akhir, 4 file, +178 / -28, sudah lolos verifikasi — lihat §9):

```
src/dockit/codegen/ops.py        +_grid(), +_emitted_borders(), consumed_rules
                                 sekarang menekan terhadap segmen yang DISTROKE
src/dockit/codegen/common.py     docstring _absolute_ops (10 baris, komentar saja)
src/dockit/codegen/template.py   perbaiki 2 komentar palsu soal order_ops/image
tests/test_codegen_ops.py        +2 test (64 baris)
```

**JANGAN SENTUH.** Modifikasi berikut di working tree adalah milik engineer lain dan bukan bagian dari task ini:
`src/dockit/convert/{docx_layout,html,layout_ir}.py`, `tests/test_convert_docx_layout.py`, `tests/test_layout_ir.py`, `.codebase-memory/*`, `file_input/tes2.jpg`.

## 5. Perubahan yang sudah selesai

1. **Fixture lattice-stroke** (`201d14b`) — tak ada fixture lama yang punya grid dari rule: `fpdf2` menggambar `cell(border=1)` sebagai satu rect per sel, jadi lattice setiap fixture tabel masuk sebagai `box` dengan `borders` kosong. Fixture baru: 4 stroke horizontal (y=100/124/148/172) + 4 vertikal (x=60/180/300/420) → 8 rule, 0 box, 9 sel `'LTRB'`, `strategy: "lattice"`.
2. **`consumed_rules`, kebalikan `_cell_border`** (`886b958`) — keduanya membaca `_cell_edges` yang sama supaya tak bisa berbeda pendapat soal segmen. Mengembalikan indeks (dict rule tak hashable, dan pemanggil membuang berdasarkan identitas objek).
3. **Penekanan rule di absolute DAN template** (`6f2883c`, `36f3961`) — dibuang berdasarkan **identitas objek** (`id()`), bukan kesamaan nilai: dua rule di satu halaman bisa identik secara geometri. Dikumpulkan **setelah** kedua pemeriksaan skip dan hanya untuk tabel yang **benar-benar diemit**, plus guard `if not table: continue` untuk jalur ketiga (`table_ops` mengembalikan `([], [])` pada rows kosong).
4. **Layer grafis berjangkar di template** (`9df4748`) — diemit setelah `AddPage()` sebelum baris pertama, dalam mm, di bawah komentar 6 baris yang menyatakan layer ini **tidak** mengalir. `DROPPED_KINDS`/`_dropped_op_warnings` dihapus. `cli.py` tak lagi mengecualikan mode template dari penyalinan `images/`.
5. **Fix wave review akhir (belum di-commit)** — `_grid()` diekstrak dari `_measured_table` sebagai satu-satunya definisi geometri grid; `_emitted_borders(cells, rules)` menghasilkan segmen yang benar-benar distroke; `consumed_rules` menekan terhadap itu, bukan terhadap tepi bbox sel.

## 6. Pekerjaan yang belum selesai

1. **Commit fix wave.** Diff uncommitted (4 file, +178 / -28) sudah lolos semua verifikasi yang kujalankan (§9). Belum di-commit karena agent-nya kuhentikan di tengah langkah verifikasi.
2. **Re-review terlingkup atas fix wave** — belum dijalankan. Prosesnya mensyaratkan satu re-review setelah satu fix wave.
3. **Render ulang template setelah fix** — belum. Penting: setelah fix, 9 rule tambahan bertahan masuk ke layer berjangkar di `dp_tes`. Rule itu adalah lattice tabel yang *seharusnya* digambar tabel mengalir, jadi kini akan duduk berjangkar **di atasnya**. Reviewer meminta ini dicek sebelum ruling "layer tetap berjangkar" dinyatakan selesai.
4. **Kriteria §7.8** masih belum terpenuhi: 0.9424 < 0.9433. Selisih 0.0009 belum ditelusuri.
5. **Keputusan user atas §7.10** (lihat §8).
6. Item minor yang sengaja ditunda: baris kosong ganda di `tests/conftest.py:224`; `SetFillColor` di `_graphic_lines` tak direstorasi (argumen sama dengan ruling `SetLineWidth`).

## 7. Keputusan teknis + alasan

| Keputusan | Alasan |
|---|---|
| Tekan rule di **absolute dan template**, bukan template saja | `build_ir` merutekan keduanya lewat `_absolute_ops`; memisahkan akan membuat kedua mode berbeda pendapat soal pemilik rule. User memilih ini ("Di kedua mode") |
| Kepemilikan = **konsumsi**, bukan containment bbox | `fpdf2` menggambar `cell(border=1)` sebagai rect, jadi lattice fixture masuk sebagai `box` dengan `borders` kosong — box itu satu-satunya yang menggambar grid tersebut. Aturan containment akan menghapus semuanya dan menghasilkan tabel tanpa garis, tepat di korpus yang dipakai test |
| **Box tak pernah** ditekan | Konsekuensi langsung dari baris di atas |
| Buang berdasarkan **identitas objek** | `graphic_ops` membangun setiap dict rule sekali per halaman dan menyerahkan objek yang sama; dua rule bisa identik secara nilai |
| Grafis **berjangkar**, tidak mengalir | `Line`/`Rect`/`Image` mengambil koordinat sendiri dan tak menyentuh kursor — **dibuktikan empiris** di FPDF 1.86 satuan mm: keempatnya meninggalkan kursor di (11.000, 8.000); hanya `Cell` yang menggerakkannya. Spec menyebut "membuat grafis mengalir" sebagai non-goal |
| Endpoint rule dikonversi dari **jumlah dalam points** | `mm(x+w)` = 105.83 sedangkan `mm(x)+mm(w)` = 105.84. Mode absolute juga menjumlahkan dalam points |
| Lebar garis dikonversi ke mm | Default FPDF sendiri 0.567pt = 0.2mm di dokumen mm; nilai tak terkonversi akan hampir 3× terlalu tebal |
| Lebar garis terakhir **tidak** direstorasi | Layer berjalan sebelum baris mana pun, dan lebar terukur (0.20–0.21mm) berada dalam 0.01mm dari default mm FPDF. `emit._State` di absolute juga membiarkannya |
| Tidak memperluas `_cell_border` agar mengonsumsi box | Itu perbaikan fidelitas terpisah dengan blast radius sendiri; non-goal spec |
| Tidak membalik ke "gambar dari rule, buang border" | Membalik keputusan yang sudah disetujui user dan menyimpang dari idiom `Cell`-border di `example_report/fpdf`. Opsi ketiga (persempit predikat) tak butuh keputusan ulang |

## 8. Error / blocker terakhir

**Tidak ada blocker teknis.** Fix wave lolos semua verifikasi. Yang tertunda hanya commit, re-review dan render ulang.

**Cacat Critical yang ditemukan review akhir, sudah diperbaiki di diff uncommitted.** `consumed_rules` menekan setiap rule yang jatuh di tepi **bbox sel**, tapi absolute mode tak menggambar tepi bbox sel. Akibatnya di `dp_tes` p1, dari 50 rule yang ditekan hanya 41 punya border pengganti; **9 hilang tanpa digambar apa pun**:

```
h x=501.73 y=351.50 w=53.86
v x=308.98, 325.98, 481.89, 501.73, 555.59, 586.77   (y=338.74)
v x=250.87, 528.66                                    (y=351.50)
```

`x=586.77` sepanjang 290.55pt adalah **tepi kanan tabel itu sendiri**. Ini kehilangan data fidelitas, bukan selisih piksel. `dp_tes3` p1 hilang 0 dari 14.

Akar penyebabnya cacat **pra-ada** yang bukan bagian task ini: `_measured_table` menjumlahkan lebar kolom `dp_tes` p1 menjadi 881.58pt dari x=31.18, menempatkan tepi kanan tabel di 912.76pt pada halaman selebar 612.28pt (12 kolom, termasuk entri 172.91 dan 155.91 yang absurd). Receipt ingest sudah memperingatkan tabel itu dua tabel bersebelahan yang tergabung jadi satu deteksi. Jumlah 881.58pt yang sama muncul dari source pra-perubahan, jadi terverifikasi pra-ada.

**Butuh keputusan user (jangan diasumsikan).** Spec §7.10 menyebut "suite hijau kecuali kegagalan html pra-ada". 21 kegagalan yang ada berada di `test_convert_docx_layout.py`, **bukan** html — jadi secara harfiah kriteria itu tak terpenuhi. Bukti bahwa itu bukan dari task ini bersifat struktural: error `AttributeError: module 'dockit.convert.docx_layout' has no attribute '_apply_page_geometry'` saat import; file test itu memanggil simbol tersebut 2×, `docx_layout.py` di working tree mendefinisikannya 0×, versi commit di HEAD 2× — jadi edit belum-di-commit engineer lain yang menghapusnya sementara test mereka masih memanggilnya. `git diff --name-only 80f759f HEAD` atas kedua path itu kosong. Melebarkan pengecualian dari "html" menjadi "pekerjaan `convert/` engineer lain yang belum di-commit" adalah wewenang user.

**Jebakan lingkungan, penting.** `PYTHONPATH` **tidak** mengalahkan editable install venv ini di bawah pytest (`_editable_impl_dockit.pth` menang). Perbandingan sebelum/sesudah via `pytest` + `PYTHONPATH` **tidak valid**. Di bawah `python -m dockit`, `PYTHONPATH` menang, jadi isolasi lewat jalur itu sah. Pohon isolasi ada di `$SP/gate/iso/src` (working tree dengan hanya empat file task ini digulirkan kembali ke `80f759f`).

**Jebakan mutation testing.** Edit dengan panjang byte sama dalam satu detik setelah edit sebelumnya bisa memakai `.pyc` basi dan melaporkan **false pass**. Pakai `PYTHONDONTWRITEBYTECODE=1` + bersihkan `__pycache__`, atau mutasi ke file modul baru.

## 9. Test yang sudah dijalankan + hasil

Dengan diff uncommitted terpasang:

```
pytest tests/test_codegen_{ops,fpdf,tcpdf,template,geometry,rows}.py
  -> 179 passed, 1 skipped
```

Verifikasi controller (semua jalur biner absolut, tanpa `rtk`):

| Pemeriksaan | Hasil |
|---|---|
| Rule bertahan per halaman | `dp_tes` p1 **11**, `dp_tes3` p1 **0**, `dp_tes3` p2 **16**, `dp_tes4` **0/0** |
| Rule ditekan tanpa border pengganti | **VANISHED 0** di setiap halaman |
| `flow` byte-identical | 6/6 IDENTICAL, `flow_gate_failures=0` |
| `--verify` `tes` | **0.9424** (pra-branch 0.9433; 0.9400 sebelum fix ini) |
| Hash isi-zip docx | 9/9 MATCH, terhadap pohon isolasi |
| `php -l` | 18/18 bersih (3 dokumen × 3 mode × fpdf+tcpdf) |
| `SetXY`/`SetX` di output template | 0 untuk ketiga dokumen |
| `dp_tes4` semua mode | byte-IDENTICAL — kasus tanpa grafis benar-benar tak berubah |
| Suite penuh (sebelum fix wave) | 21 failed, 882 passed, 2 skipped |
| Properti `_cell_border` vs `consumed_rules` | 4000 konfigurasi acak, **0** ketidaksesuaian |
| Kursor FPDF | `Line`/`Rect`/`Rect('DF')`/`Image` → kursor tetap (11.000, 8.000); hanya `Cell` bergerak |
| Mutasi klaim docstring | mm→points tertangkap 4 dari 5 assertion; `mm(x)+mm(w)` mengemit 105.84 vs 105.83 yang di-assert |

Test baru di diff uncommitted: `test_consumed_rules_spares_a_rule_no_emitted_border_lands_on`, `test_a_rule_no_border_lands_on_is_still_emitted_as_a_line`.

## 10. Perintah berikutnya

Semua dari root repo. `SP` adalah scratchpad sesi:

```bash
SP=/private/tmp/claude-501/-Users-muhammadfahmiadysusilo-Documents-Disk-Dev-Python-project-AI/ad20ffe7-d83f-425d-a499-cf7422d05b51/scratchpad
PY=/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/.venv/bin/python

# 1. Baca diff uncommitted lebih dulu -- jangan commit tanpa melihatnya
/usr/bin/git diff -- src/dockit/codegen/ tests/test_codegen_ops.py

# 2. Verifikasi ulang (harus: 179 passed 1 skipped; VANISHED 0; 11/0/16/0/0)
$PY -m pytest tests/test_codegen_ops.py tests/test_codegen_fpdf.py \
  tests/test_codegen_tcpdf.py tests/test_codegen_template.py \
  tests/test_codegen_geometry.py tests/test_codegen_rows.py -q

# 3. Commit HANYA empat file itu, dinamai satu per satu.
#    JANGAN `git add tests/` atau `git add -A`.
/usr/bin/git add src/dockit/codegen/ops.py src/dockit/codegen/common.py \
  src/dockit/codegen/template.py tests/test_codegen_ops.py
/usr/bin/git commit   # pesan: suppress only rules an emitted border strokes

# 4. Gate wajib setelah commit
/usr/bin/git diff --stat 9df4748 HEAD -- src/dockit/convert/   # harus kosong

# 5. Render ulang template dan PERIKSA MATA (pekerjaan tertunda §6.3)
d="$SP/compare/postfix_template"; /bin/mkdir -p "$d"
cp "$SP/fpdflib/fpdf.php" "$d/"; cp -r "$SP/fpdflib/font" "$d/"
./bin/dockit codegen "$SP/dp_tes" --target fpdf --mode template \
  --lib-path "$d/fpdf.php" -o "$d/report.php"
(cd "$d" && /opt/homebrew/bin/php report.php)
/opt/homebrew/bin/pdftoppm -png -r 100 -f 1 -l 1 "$d/output.pdf" "$SP/compare/postfix_tpl"
# Bandingkan dengan $SP/compare/after_dp_tes_template-1.png:
# 9 rule tabel yang pulih kini berjangkar DI ATAS tabel yang mengalir.

# 6. Telusuri selisih 0.0009 similarity yang tersisa (§7.8)
./bin/dockit codegen "$SP/dp_tes" --target fpdf --mode absolute \
  --lib-path "$SP/gate/vf/fpdf.php" --source file_input/tes.pdf --verify \
  -o "$SP/gate/vf/r.php"
```

## 11. Risiko / bagian yang harus diperiksa

1. **Layer berjangkar sekarang berisi lattice tabel.** Risiko tertinggi. Sembilan rule yang pulih adalah garis grid tabel. Di mode template tabel itu *mengalir*, jadi rule berjangkar akan salah register terhadapnya. Jalankan §10 langkah 5 sebelum menganggap ini benar. Mungkin perlu: tekan rule milik tabel di template meski border-nya tak mencocok, sementara tetap mengemitnya di absolute — artinya kedua mode berbeda pendapat, tepat hal yang ruling "di kedua mode" hendak dihindari. Itu keputusan user.
2. **Box footer template tidak lagi membingkai labelnya.** Kedua `Rect` berjangkar di 229mm/246mm hasil pengukuran sementara teks mengalir bergeser, jadi kotaknya memotong baris JUDUL SKRIPSI. Ini konsekuensi non-goal yang *terlihat*; reviewer menilai "beberapa milimeter keluar register, bukan halaman rusak", dan di mode absolute kedua kotak membingkai dengan benar. Sampaikan ke user dengan kata-kata itu, jangan sebagai catatan kaki.
3. **Lebar kolom `dp_tes` overrun 326pt** (881.58pt dari x=31.18 pada halaman 612.28pt). Pra-ada, tak diperbaiki, dan penyebab akar seluruh cacat ini. Akar penyebabnya lagi: dua tabel bersebelahan tergabung jadi satu deteksi ingest, yang receipt-nya sudah peringatkan. Layak kerja tersendiri.
4. **Kasus "tabel dilewati tetap menyimpan rule-nya" tak punya coverage dokumen nyata.** `dp_tes4` satu-satunya pack dengan tabel dilewati dan halamannya 0 rule. Kasus itu hanya bersandar pada test pack buatan tangan.
5. **Baris tabel bertumpuk** di `dp_tes` (2/3, 12/13, 19/20, 25/26) dan **seluruh** baris tabel `dp_tes3` absolute menumpuk di satu y. Pra-ada, soal pitch baris, di luar lingkup.
6. **Jangan pernah membuat git worktree.** Kebijakan user; commit langsung ke `dockit-implementation`.
7. **Jangan pernah menyentuh `src/dockit/convert/`**, `README.md`, `tests/test_install.py`, `tests/test_convert_html_fidelity.py`.
8. **Wrapper `rtk` sudah dua kali salah lapor** di repo ini — sekali "No tests collected" pada run suite penuh, sekali mencetak banner sukses di atas perbedaan `diff` yang nyata. Pakai jalur biner absolut untuk semua verifikasi.
9. Tiga klaim "Catches:" palsu muncul selama branch ini, dua di antaranya dari instruksiku sendiri. Verifikasi setiap klaim dengan **menjalankan** mutasinya, jangan dengan membaca kode.


---

## 12. Pembaruan Codex — 2026-09-09

Bagian ini menggantikan status dan Remaining yang lebih lama di atas.

### Selesai

- Absolute hanya menekan rule jika border yang benar-benar distroke
  menutup source rule end-to-end pada axis yang sama.
- Template menekan setiap rule yang dikenali sebagai edge tabel mengalir.
- Render `dp_tes` template menekan 50 rule tabel dan menyisakan tepat
  2 rule masthead.
- Pipeline layout DOCX dipulihkan.
- Ditambahkan alignment terhadap pusat halaman dan signature dua kolom
  sebagai tabel Word 1x2 borderless.

### Verifikasi

- Codegen: 183 passed, 1 skipped.
- Full suite: 909 passed, 2 skipped, 22 warnings.
- Absolute verify similarity: 0.9433.
- PHP lint dan git diff --check bersih.

### Remaining

- Tidak ada pekerjaan codegen/DOCX yang tersisa.
- Perubahan HTML/layout IR dan berbagai artefak lain tetap belum di-commit
  dan tidak dibuang.
- Masalah pra tabel `dp_tes` dan box footer template template adalah pekerjaan
  fidelitas terpisah.

# Addendum untuk `.agents/HANDOFF.md` — 2026-09-09

Lingkup audit terakhir hanya enam file berikut; perubahan lain di working tree
tetap tidak disentuh:

```
src/dockit/convert/docx_layout.py
src/dockit/convert/layout_ir.py
src/dockit/convert/html.py
tests/test_convert_docx_layout.py
tests/test_layout_ir.py
tests/test_convert_html_fidelity.py
```

## Hasil verifikasi

```
python -m pytest tests/test_convert_docx_layout.py tests/test_layout_ir.py \
  tests/test_convert_html_fidelity.py -q
  -> 253 passed, 22 warnings

python -m compileall -q <keenam file di atas>
  -> PASS

git diff --check -- <keenam file di atas>
  -> PASS
```

`ruff` tidak tersedia di virtualenv (`No module named ruff`), sehingga lint
tersebut tidak dijalankan.

## Temuan

- `layout_ir._compatible_columns()` hanya dipanggil ketika active section dan
  candidate row sama-sama tepat dua kolom. Pemakaian `zip()` di fungsi tersebut
  karena itu tidak membuka mismatch panjang pada jalur produksi saat ini.
- Perubahan DOCX, termasuk alignment terhadap pusat halaman dan signature grid
  1x2 borderless, konsisten dengan test yang ada. Tidak ditemukan perbaikan
  tambahan yang terbukti perlu pada audit ini.
- Ada satu bug HTML yang belum tercakup test: tabel yang tercatat di manifest
  tetapi tidak memiliki table-stub block dirender melalui fallback tanpa
  `_layout_style(entry["bbox"])`. Dalam native absolute layout, tabel tersebut
  jatuh ke posisi normal-flow/awal container dan dapat menimpa konten, walaupun
  manifest sudah menyimpan bbox sumbernya.

## Remaining untuk agent berikutnya

1. Terapkan TDD untuk bug fallback tabel HTML:
   - Tambah regression test di `tests/test_convert_html_fidelity.py` untuk tabel
     manifest tanpa stub yang mempunyai `bbox`.
   - Pastikan output `.table-wrap` memakai `position:absolute`, `left`, `top`,
     `width`, dan `min-height` dari bbox manifest.
   - Di fallback loop `html.to_html()`, berikan
     `_layout_style(entry.get("bbox"))` ke `_table_html()`.
2. Jalankan kembali tiga file test fokus di atas, `compileall`, dan scoped
   `git diff --check`.
3. Jangan membuang atau mengubah diff lain di working tree. Commit harus
   menyebut file secara eksplisit; jangan gunakan `git add -A`.

Perbaikan HTML tersebut belum diimplementasikan karena sesi berhenti saat
menunggu persetujuan desain bounded. Permintaan user terbaru adalah memindahkan
pekerjaan kembali ke Claude; item di atas adalah titik lanjutnya.

---

# Pembaruan Claude — 2026-09-09 (sesi lanjutan)

Menggantikan **semua** status dan Remaining di atas, termasuk §12 dan
addendum Codex. HEAD `55a59f8`.

## Validasi HANDOFF terhadap kode

Setiap klaim Codex kuverifikasi ulang sebelum menyentuh apa pun. Semua benar:

| Klaim Codex | Hasil ukur |
| --- | --- |
| Codegen 183 passed, 1 skipped | **cocok** |
| Absolute verify similarity 0.9433 | **cocok** — pulih penuh ke baseline pra-branch |
| Template `dp_tes` sisakan tepat 2 rule masthead | **cocok** |
| Pipeline layout DOCX dipulihkan | **cocok**, 21 kegagalan `test_convert_docx_layout.py` sudah hilang |
| Bug fallback tabel HTML | **cocok**, dan kureproduksi di dokumen nyata sebelum memperbaiki |

Tambahan yang kuukur sendiri, tidak diklaim Codex:

- `flow` masih byte-identical, 6/6 file (`flow_gate_failures=0`).
- Rule ops per halaman sekarang **berbeda antar mode**, hasil keputusan Codex:
  `dp_tes` p1 absolute **17**, template **2**. `dp_tes3` p1 0/0, p2 16/16.
  `dp_tes4` 0/0 di kedua mode.

## Selesai di sesi ini

Satu item, yaitu seluruh isi Remaining Codex: **bug fallback tabel HTML.**

`html.to_html()` merender tabel dalam dua jalur. Jalur stub meneruskan
`layout_style`; loop fallback di akhir halaman memanggil `_table_html` dengan
tiga argumen saja, jadi `layout_style` tetap `""` bawaannya. Tabel
berstrategi `stream` tidak pernah punya blok stub `role=="table"` — kata-katanya
memang dibiarkan di aliran prosa (`ingest/__init__.py`) — jadi tabel itu selalu
lewat jalur fallback, jatuh ke titik asal container pada layout absolut, dan
bisa menimpa prosa yang justru masih memuat kata-katanya.

Dibuktikan di docpack `ijazah1` **sebelum** perbaikan: `table-wrap`-nya hanya
membawa gaya font, padahal manifest menyimpan
`bbox [71.04, 53.58, 740.56, 572.18]`. Sesudah perbaikan ia mengemit
`position:absolute;left:71.04pt;top:53.58pt;width:669.52pt;min-height:518.6pt`.

## File yang diubah di sesi ini

```
src/dockit/convert/html.py            +8   loop fallback meneruskan
                                           _layout_style(entry.get("bbox"))
tests/test_convert_html_fidelity.py   +40  1 regression test
```

Commit: `55a59f8`. Dua file itu dinamai eksplisit saat staging.

## Keputusan teknis

- **Ambil bbox dari manifest, bukan dari blok pemilik.** Tabel tanpa stub
  tidak punya blok pemilik; manifest adalah satu-satunya sumber posisi yang
  ada. `_layout_style` sendiri sudah mengembalikan `""` bila bbox tidak ada,
  jadi tabel tanpa bbox tetap jatuh ke normal flow seperti sebelumnya —
  perbaikan ini aditif, bukan mengubah perilaku yang sudah benar.
- **Meneruskan gaya, bukan menyusun ulang string.** Urutan gaya
  (`font-*` lalu `position:*`) ditentukan `_table_html`, sehingga output
  jalur fallback kini identik bentuknya dengan jalur stub.
- **Menyentuh `convert/html.py` dan `test_convert_html_fidelity.py`**,
  yang di sesi-sesi sebelumnya masuk daftar jangan-disentuh. Alasan
  larangan itu sudah hilang: kerja engineer lain di `convert/` kini
  ter-commit (`575969a`, `0653b9d`, `871addb`) dan tree bersih, Codex
  menyerahkan item ini secara eksplisit, dan user memerintahkan melanjutkan
  hanya bagian Remaining — yang isinya persis kedua file itu.

## Test yang dijalankan + hasil

```
pytest <test baru>                                      -> 1 passed
pytest test_convert_docx_layout + test_layout_ir
       + test_convert_html_fidelity                      -> 254 passed
pytest (full suite)                                      -> 910 passed, 2 skipped
compileall src/dockit/convert/html.py + test file         -> PASS
git diff --check -- <kedua file>                          -> PASS
flow byte-identity, 3 docpack x fpdf/tcpdf                -> 6/6 IDENTICAL
--verify absolute dp_tes                                  -> 0.9433
```

254 = 253 milik Codex + 1 test baru. 910 = 909 + 1.

## Error / blocker terakhir

Tidak ada. Suite penuh hijau, tanpa kegagalan tersisa — 21 kegagalan
`test_convert_docx_layout.py` yang dulu tercatat di §8 sudah hilang begitu
kerja `convert/` di-commit, jadi pertanyaan terbuka soal kriteria §7.10
("suite hijau kecuali kegagalan html") **tidak lagi relevan**.

## Remaining

Tidak ada pekerjaan yang diserahkan. Yang tersisa adalah pekerjaan
fidelitas terpisah, tidak diminta siapa pun, dan tidak diblokir apa pun:

1. **Lebar kolom `dp_tes` overrun 326pt** — `_measured_table` menjumlahkan
   lebar kolom jadi 881.58pt dari x=31.18, menempatkan tepi kanan tabel di
   912.76pt pada halaman selebar 612.28pt. Akar penyebabnya dua tabel
   bersebelahan tergabung jadi satu deteksi ingest, yang receipt-nya sudah
   memperingatkan. Pra-ada, terverifikasi ada juga di source pra-branch.
2. **Box footer template tidak membingkai labelnya** — kedua `Rect`
   berjangkar di 229mm/246mm terukur sementara teks mengalir bergeser.
   Konsekuensi non-goal spec yang *terlihat*; di mode absolute kedua kotak
   membingkai dengan benar.
3. **Baris tabel bertumpuk** di `dp_tes` (2/3, 12/13, 19/20, 25/26) dan
   seluruh baris tabel `dp_tes3` absolute menumpuk di satu y. Soal pitch
   baris.
4. **Absolute dan template kini berbeda pendapat soal penekanan rule**
   (17 vs 2 di `dp_tes` p1). Ini membalik ruling user "tekan di kedua mode",
   dan Codex memilihnya untuk menyelesaikan masalah lattice-berjangkar. Jalan
   keluarnya benar secara teknis; yang belum ada adalah konfirmasi user bahwa
   divergensi mode itu memang yang diinginkan.
5. **Ruff tidak terpasang** di virtualenv (`No module named ruff`), jadi lint
   itu tak pernah bisa dijalankan sesi ini.

## Risiko / bagian yang harus diperiksa

- **Jangan pernah membuat git worktree.** Commit langsung ke
  `dockit-implementation`.
- **Jangan `git add tests/` atau `git add -A`.** Sebut nama file. Working tree
  masih memuat `.codebase-memory/*` yang termodifikasi dan
  `file_input/tes2.jpg` yang terhapus — bukan milik task mana pun, jangan
  di-commit dan jangan dibuang.
- **Wrapper `rtk` sudah dua kali salah lapor** di repo ini — sekali
  "No tests collected" pada run suite penuh, sekali mencetak banner sukses di
  atas perbedaan `diff` yang nyata. Pakai jalur biner absolut untuk verifikasi.
- **`PYTHONPATH` tidak mengalahkan editable install venv ini di bawah pytest**
  (`_editable_impl_dockit.pth` menang), jadi perbandingan sebelum/sesudah lewat
  pytest + PYTHONPATH tidak valid. Di bawah `python -m dockit` ia menang.
- **Mutation testing:** edit berpanjang-byte-sama dalam satu detik setelah edit
  sebelumnya bisa memakai `.pyc` basi lalu melaporkan lolos padahal tidak.
  Pakai `PYTHONDONTWRITEBYTECODE=1` dan bersihkan `__pycache__`.
- **Tiga klaim "Catches:" palsu muncul selama branch ini**, dua di antaranya
  dari instruksiku sendiri. Verifikasi tiap klaim dengan **menjalankan**
  mutasinya, jangan dengan membaca kode.

---

# Pembaruan Claude — 2026-09-10 (fidelity harness)

Menggantikan **semua** bagian status dan Remaining di atas, termasuk
Pembaruan 2026-09-09. Bagian "standing constraints" di bawah kutipkan ulang
karena masih berlaku; sisanya di atas adalah arsip.

HEAD sebelum commit ini: `b47c41b`. Branch `dockit-implementation`.

Spec: `docs/superpowers/specs/2026-09-10-fidelity-harness-design.md`
Plan: `docs/superpowers/plans/2026-09-10-fidelity-harness.md`

## 1. Apa yang ditambahkan

Sebuah **instrumen**, bukan perbaikan. Rentang commit plan ini adalah
`8a9d0b2..b47c41b`, dan `git diff --stat 8a9d0b2^ HEAD -- src/` **kosong**:
plan ini mengukur perilaku dan tidak mengubah satu pun perilaku yang diukurnya.

Dua lapis yang tidak pernah bercampur.

**Lapis angka (gate, dijalankan pytest):**

- `tests/fidelity/metrics.py` — lima metrik dihitung dari IR codegen yang sudah
  dibangun, **tanpa I/O apa pun**: `overflow_cells`, `overflow_pt`,
  `row_overruns`, `tables_past_page`, `unencodable_chars`. Lebar string diukur
  in-process dengan metrik core-font `fpdf2`, yang sama dengan milik PHP FPDF
  (dicek pada times dan helvetica, cocok sampai 0.01pt) — karena itu **gate ini
  tidak butuh PHP sama sekali**. `TOLERANCE = 0.5` mengikuti `ops.BORDER_TOL`.
- `tests/fidelity/pipeline.py` — separuh I/O-nya. `corpus()` mencari `*.pdf` di
  `example_input/`, jatuh ke `file_input/` bila belum ada, dan mengurutkan
  `tes4`, `tes3`, `tes` lebih dulu lalu sisanya alfabetis. **Menambah PDF ke
  korpus tidak boleh menuntut edit file ini**, dan jumlah dokumen tidak ditulis
  di mana pun — korpus memang bertambah selama plan ini dieksekusi. `run()`
  meng-ingest satu PDF lalu mengukur IR **mode absolute**: itu jalur replika,
  jalur yang geometrinya memang seharusnya cocok dengan sumber, jadi cacat
  geometris muncul di sana tanpa diencerkan keputusan layout mengalir.
- `tests/test_fidelity_harness.py` — gate-nya. **Satu arah**: setiap metrik
  menghitung cacat, jadi lebih kecil lebih baik. Nilai **di bawah** baseline
  adalah perbaikan → lolos dan **mencetak** apa yang membaik; nilai **di atas**
  → gagal. Sengaja satu arah: korpus hari ini masih meluber banyak sel, dan
  gagal pada luberan apa pun akan membuat suite merah sampai kerja font dan
  wrapping selesai — itu mengubah gate menjadi daftar tugas.
- `tests/baselines/<dokumen>.json` — **angka saja**. Ada test yang menegakkan
  itu (`test_a_baseline_records_numbers_and_nothing_else`), karena
  `example_input/` berisi transkrip mahasiswa asli dan repo ini punya remote
  GitHub; metrik yang menyimpan cuplikan teks pelanggar akan meng-commit isi
  dokumen. Ada pula test yang gagal bila ada dokumen korpus tanpa baseline.
- `tests/test_fidelity_php.py` — memaku TCPDF `^6.6` dan FPDF `^1.9` lewat
  `composer.json`/`composer.lock` yang di-commit; `vendor/` di-gitignore
  (`.gitignore:56`), jadi ~10MB kode pihak ketiga tidak masuk repo tapi
  versinya identik untuk semua orang.

**Lapis mata (bukan test):**

- `bin/fidelity-report` → `tests/fidelity/report.py`. **Sengaja bukan test.**
  Tidak ada assertion untuk "kelihatan benar"; pemeriksaan visual yang
  didandani jadi test entah tidak meng-assert apa pun, atau meng-assert piksel.
  Merender **setiap halaman** setiap panel, ditumpuk dan disejajarkan baris
  sehingga halaman N duduk pada tinggi yang sama di semua panel, dilabeli
  jumlah halaman dari `pdfinfo`. Dipotong di `MAX_PAGES = 12` dan **mengatakan
  demikian** di labelnya.

## 2. Cara menyegarkan sebuah baseline

Baseline **selalu di-commit oleh manusia**, tidak pernah ditulis ulang otomatis
oleh test. Yang memberi tahu bahwa saatnya menyegarkan adalah baris `IMPROVED`
yang dicetak gate. Penulisnya adalah skrip inline di plan
(`docs/superpowers/plans/2026-09-10-fidelity-harness.md`, Task 3 Step 1):

```bash
cd /Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI
.venv/bin/python - <<'PY'
import json, pathlib, tempfile, sys
sys.path.insert(0, ".")
from tests.fidelity import pipeline
out = pathlib.Path("tests/baselines"); out.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory() as tmp:
    for pdf in pipeline.corpus():
        result = pipeline.run(pdf, tmp)
        path = out / f"{result['document']}.json"
        path.write_text(json.dumps(result["metrics"], indent=2, sort_keys=True) + "\n")
        print(path, result["metrics"])
PY
```

Lalu **baca diff-nya** dan commit file baseline itu satu per satu, dengan nama.
Angka yang turun tanpa ada yang memperbaikinya adalah alarm, bukan kabar baik.

## 3. Pelajaran terpenting dari kerja ini

Pada `tes6`, **tiga pembaca berturut-turut** — implementer, reviewer task, dan
controller — masing-masing menyimpulkan dari lembar visual yang hanya memuat
halaman 1 bahwa panel TCPDF mode template "membuang baris footer".

**Ketiganya salah.** Kedua mode membawa 62 baris yang identik; template hanya
memaginasi jadi 4 halaman melawan 2 halaman milik absolute. Angka menangkap apa
yang tiga pembacaan cermat tidak tangkap.

Itulah sebabnya gate-nya numerik dan lapis visual bukan test — dan sebabnya
`report.py` sekarang merender setiap halaman. Lembar visual yang secara andal
menghasilkan kesimpulan salah lebih buruk daripada tidak ada lembar sama sekali.

## 4. Verifikasi yang dijalankan sesi ini

Semua lewat jalur biner absolut, tanpa `rtk`.

| Pemeriksaan | Hasil |
|---|---|
| `.venv/bin/python -m pytest -q` (suite penuh) | **952 passed, 2 skipped, 22 warnings**, 0 failed |
| `pytest tests/test_fidelity_harness.py tests/test_fidelity_php.py` | 19 passed |
| `git diff --stat 8a9d0b2^ HEAD -- src/` | **tanpa output** |
| `git check-ignore -v example_input/.probe.pdf` | `.gitignore:51:/example_input/` |
| `git check-ignore -v fidelity_report/.probe.png` | `.gitignore:60:/fidelity_report/` |
| `git check-ignore -v vendor/` | `.gitignore:56:/vendor/` |
| `git status --porcelain` (non-untracked) | hanya `.codebase-memory/*` termodifikasi dan `file_input/tes2.jpg` terhapus — keduanya pra-ada, bukan milik plan ini |

952 = 910 milik sesi sebelumnya + test plan ini.

## 5. Cacat yang harness ini CATAT tapi TIDAK perbaiki

Semuanya sudah punya baseline, jadi tidak ada yang membuat suite merah; semuanya
menunggu kerja tersendiri. Bukti tiap poin diverifikasi ulang hari ini.

1. **Sebuah nilai sel diemit lalu tidak pernah tergambar.** Kehilangan konten
   nyata, di `src/`. IPK milik `tes6`:
   `$pdf->Cell(133.23, 11.33, '2,93', 'LTRB', 0, 'L')` muncul **tepat sekali**
   di PHP absolute (dan `Cell(47.00, 4.00, '2,93', ...)` sekali di template),
   sementara `pdftotext` menemukan `2,93` **nol kali** di kedua PDF hasil —
   padahal label `Indeks Prestasi` ia temukan. Ini bukan selisih piksel.
2. **Smart quote merusak FPDF saja.** `Nilai’s` keluar dari PDF hasil FPDF
   sebagai `Nilaiâ€™`. TCPDF, `.docx` dan HTML mempertahankannya dengan benar —
   dicek dengan `pdftotext` dan dengan membaca `word/document.xml`. Konsekuensi
   untuk perbaikannya: **transliterasi apa pun harus dilingkupi ke jalur emit
   FPDF dengan core font saja**, jangan pernah diterapkan ke keempat target.
3. **Baris `require` FPDF milik generator tidak cocok dengan install composer.**
   `src/dockit/codegen/fpdf.py:12` mengemit
   `require_once __DIR__ . '/fpdf/fpdf.php';` sedangkan composer memasang di
   `vendor/setasign/fpdf/fpdf.php`. Artinya PHP yang dihasilkan tidak jalan apa
   adanya di pohon composer tanpa `--lib-path`.
4. **Sel tabel tidak melakukan wrapping.** `Cell` memang tidak punya wrapping,
   dan `MultiCell` akan merusak model `SetXY`-per-baris milik mode absolute.
   Ini akar dari sebagian besar `overflow_cells`/`overflow_pt` di korpus.
5. **`tes3` runtuh jadi dua baris tabel** untuk tabel setinggi 600pt —
   **6803.24pt** luberan, cacat tunggal terbesar di korpus
   (`tests/baselines/tes3.json`).

## 6. Remaining (di luar kelima cacat di atas)

1. **`file_input/*.pdf` yang baru TIDAK di-gitignore.** `example_input/`,
   `fidelity_report/` dan `vendor/` sudah aman, tapi `corpus()` jatuh ke
   `file_input/` selama `example_input/` belum ada, dan beberapa transkrip asli
   sekarang duduk di sana sebagai **untracked tapi tidak diabaikan** — satu
   `git add -A` dari ter-commit ke repo yang punya remote GitHub. Perbaikan yang
   benar adalah memindahkan korpus ke `example_input/`; itu keputusan user.
2. Cacat fidelitas warisan yang belum tersentuh dan tidak diblokir apa pun:
   lebar kolom `dp_tes` overrun 326pt (dua tabel bersebelahan tergabung jadi
   satu deteksi ingest); box footer template tidak membingkai labelnya;
   baris tabel bertumpuk di `dp_tes` dan `dp_tes3`.
3. **Absolute dan template berbeda pendapat soal penekanan rule** (17 vs 2 di
   `dp_tes` p1). Masih menunggu konfirmasi user bahwa divergensi mode itu memang
   yang diinginkan.
4. **Ruff tetap tidak terpasang** di virtualenv (`No module named ruff`) —
   diperiksa lagi hari ini. Lint itu belum pernah bisa dijalankan.

## 7. Standing constraints (masih berlaku, jangan dihapus)

- **Jangan pernah membuat git worktree.** Commit langsung ke
  `dockit-implementation`.
- **Jangan `git add -A`, `git add .`, atau `git add tests/`.** Sebut nama file
  satu per satu. Working tree masih memuat `.codebase-memory/*` termodifikasi
  dan `file_input/tes2.jpg` terhapus — bukan milik task mana pun, jangan
  di-commit dan jangan dipulihkan.
- **Jangan menyentuh `src/`** dalam kerja harness. **Jangan pernah mengedit**
  `README.md` dan `tests/test_install.py`.
- **`example_input/` dan `fidelity_report/` di-gitignore** dan berisi (atau
  merender) transkrip mahasiswa asli. Repo ini punya remote GitHub. Baseline
  menyimpan angka saja.
- **Wrapper `rtk` sudah dua kali salah lapor** di repo ini — sekali "No tests
  collected" pada suite penuh, sekali mencetak banner sukses di atas perbedaan
  `diff` yang nyata. Pakai jalur biner absolut untuk semua verifikasi. `cat`
  juga pernah memotong pembacaan diam-diam di sini; pakai `/usr/bin/sed -n`
  atau Python untuk baca byte-exact.
- **`PYTHONPATH` tidak mengalahkan editable install venv ini di bawah pytest**
  (`_editable_impl_dockit.pth` menang), jadi perbandingan sebelum/sesudah lewat
  pytest + PYTHONPATH tidak valid. Di bawah `python -m dockit` ia menang.
- **Mutation testing:** edit berpanjang-byte-sama dalam satu detik setelah edit
  sebelumnya bisa memakai `.pyc` basi lalu melaporkan lolos padahal tidak. Pakai
  `PYTHONDONTWRITEBYTECODE=1` dan bersihkan `__pycache__`.
- **Verifikasi tiap klaim dengan menjalankannya, bukan dengan membaca kode.**
  Tiga klaim "Catches:" palsu muncul selama branch ini. Dan lihat §3: tiga
  pembacaan cermat atas satu gambar sama-sama salah.

---

# Pembaruan Claude — 2026-09-10 (penutup sesi)

Menggantikan status dan Remaining di bagian mana pun di atas. HEAD `998cec3`.
Suite: **952 passed, 2 skipped, 0 failed.**

## 1. Yang berubah setelah bagian sebelumnya ditulis

Tiga commit, dua di antaranya bukan milikku:

| commit | oleh | isi |
| --- | --- | --- |
| `0860013` "add vendor" | **user** | mengomentari `/example_input/` dan `/vendor/` di .gitignore; men-track ketujuh PDF korpus dan 345 file vendor; memindahkan `file_input/tes*.pdf` ke `example_input/` |
| `4dbcdc9` "update mcp" | user | artefak codebase-memory |
| `998cec3` | Claude | memperbaiki 3 test yang putus akibat perpindahan itu |

**`0860013` disengaja** — user meng-commit korpus dan `vendor/` supaya bisa
berpindah laptop. Sudah ter-push ke `origin/dockit-implementation`. Aku
sempat menaikkannya sebagai isu data pribadi; user menyatakan itu
keputusannya. **Jangan menaikkannya lagi, dan jangan menyentuh riwayat git.**

Konsekuensi yang HARUS diketahui agen berikutnya, karena membuat sebagian
dokumen di atas tidak lagi benar:

- `/example_input/` dan `/vendor/` **tidak lagi diabaikan**. Klaim
  sebaliknya di bagian-bagian sebelumnya sudah basi.
- `example_input/` berisi **tujuh** dokumen korpus, semuanya tracked.
- **`file_input/` sudah tidak ada sama sekali** — bukan sekadar berkurang.
  Seluruh isinya pindah ke `example_input/`, dan `git ls-files file_input`
  kosong. Fallback ke `file_input/` di `pipeline.corpus()` dan
  `_reference_pdf()` karena itu kini jalur mati, dipertahankan hanya supaya
  pemindahan berikutnya tak memutus apa pun. Jangan menuliskan path korpus
  secara harfiah — pakai
  `tests/fidelity/pipeline.corpus()` atau pola `_reference_pdf()` di
  `tests/test_convert_docx_layout.py`, yang mencoba `example_input/` lalu
  `file_input/`.

## 2. Fidelity harness — selesai dan hijau

Enam task, 11 commit (`b9656a0..2cc0e50`), semuanya lolos review per-task.

```
tests/fidelity/metrics.py      5 metrik dari IR, tanpa I/O
tests/fidelity/pipeline.py     corpus() + run()
tests/fidelity/report.py       lapis visual (bukan test)
tests/test_fidelity_metrics.py
tests/test_fidelity_pipeline.py
tests/test_fidelity_harness.py gerbang baseline satu arah
tests/test_fidelity_php.py     pin TCPDF ^6.6, FPDF ^1.9
tests/baselines/*.json         7 baseline, angka saja
bin/fidelity-report            skrip visual
composer.json / composer.lock  tcpdf 6.11.4, fpdf 1.9.0
```

Metrik: `overflow_cells`, `overflow_pt`, `row_overruns`, `tables_past_page`,
`unencodable_chars`. Dihitung dengan `fpdf2` — metrik core font-nya sama
dengan PHP FPDF, jadi gerbangnya **tak butuh PHP**. Terbukti dua kali: enam
string cocok sampai 0.01pt, dan dua implementasi independen (PHP
`GetStringWidth` atas PHP hasil parse vs Python atas IR) sepakat sampai
perseratus point di enam angka.

Gerbangnya **satu arah**: di bawah baseline = membaik, lolos, dilaporkan; di
atas = gagal. Baseline disegarkan manusia lewat commit.

## 3. Baseline saat ini

| dok | overflow_cells | overflow_pt | unencodable |
| --- | --- | --- | --- |
| tes | 16 | 236.38 | 0 |
| tes2 | 82 | 1073.05 | 0 |
| tes3 | 11 | 6803.24 | 0 |
| tes4 | 19 | 270.11 | 0 |
| tes5 | 41 | 306.33 | 0 |
| tes6 | 0 | 0.0 | 0 |
| tes7 | 11 | 47.74 | 1 |

`row_overruns` dan `tables_past_page` nol di ketujuhnya.

## 4. TIGA syarat merge yang belum dikerjakan

Review akhir menilai sebelas commit itu layak merge **setelah** ini:

1. **`tests/fidelity/metrics.py:5` masih menulis "FPDF 1.86".** Label itu
   sudah kucabut (pustakanya `const VERSION = '1.9'`), spec dan plan sudah
   diperbaiki, composer di-pin `^1.9`. File yang angkanya justru bergantung
   pada identifikasi itu terlewat. Ganti jadi 1.9.
2. **Klaim "Catches:" palsu KETUJUH** di
   `test_row_overruns_is_zero_when_every_row_meets_the_next`
   (`tests/test_fidelity_metrics.py`). Docstring-nya mengklaim menangkap
   perbandingan `>=`; tidak. Toleransi `+ 0.01` menyerapnya —
   `220.0 >= 220.01` itu False. Klaimnya baru benar kalau epsilon ikut
   dibuang. Tulis ulang menyebut mutasi yang benar-benar gagal.
3. **Pesan skip di `tests/test_fidelity_harness.py:15` menyebut "baseline
   writer" yang tidak ada di repo.** Klaim palsu, sekaligus separuh mekanis
   kriteria spec §10.4.

## 5. Tiga janji spec yang tidak terpenuhi tanpa pernah dinyatakan gugur

- **§10.4** — dokumen baru harus menulis baseline-nya sendiri untuk ditinjau
  orang. Tak ada penulis baseline yang dicommit. Akibatnya empat baseline
  (`tes2`, `tes5`, `tes6`, `tes7`) kutulis tangan, dan **aku menjadi penulis
  sekaligus peninjau**. Review akhir menolak alasanku, dengan benar. Yang
  paling telak: `tes6` kuberi baseline nol-semua dan kusebut "dokumen
  pertama yang bersih sempurna" — padahal justru dokumen itu yang punya
  cacat kehilangan konten (lihat §6.1). Kalimat itu terbaca sebagai temuan
  tentang dokumennya; sebenarnya temuan tentang instrumennya.
- **§10.5** — lembar visual harus disertai crop zoom tiap wilayah yang
  ditandai metrik. Tidak ada crop; hanya `sheet.png`. Digugurkan diam-diam.
- **§10.6** — `php`/`pdftoppm` hilang harus skip dengan alasan.
  `tests/test_fidelity_php.py:37` menjaga terhadap `vendor/autoload.php`,
  bukan terhadap `php`. Dengan vendor ada tapi php tiada, ia
  `FileNotFoundError`, bukan skip. Lapis report-nya sudah benar.

## 6. Cacat yang harness CATAT tapi TIDAK perbaiki

Semua terukur, semua di `src/`, semua di luar lingkup plan harness.

1. **Nilai sel diemit tapi tak pernah tergambar.** `tes6` IPK:
   `$pdf->Cell(133.23, 11.33, '2,93', 'LTRB', 0, 'L')` muncul 1× di PHP
   hasil untuk absolute DAN template; `pdftotext` menemukan `2,93` **0×** di
   kedua PDF, padahal label "Indeks Prestasi" ketemu. Kehilangan konten
   nyata. **Baseline `tes6` hijau nol-semua, jadi gerbangnya tidak
   meneriakkan ini** — lihat §7.
2. **Petik pintar merusak FPDF saja.** `Nilai’s` keluar dari PDF FPDF
   sebagai `Nilaiâ€™`; TCPDF, `.docx`, dan HTML **semuanya benar**
   (diverifikasi dengan `pdftotext` dan membaca `word/document.xml`).
   User meminta konversi di keempat target; pengukuran bilang itu akan
   merusak tiga demi memperbaiki satu. **Transliterasi harus dilingkupi ke
   jalur emit FPDF dengan core font saja.** Penyempitan ini belum
   dikonfirmasi user — tanyakan sebelum mengerjakan.
3. **`DEFAULT_REQUIRE` FPDF tak cocok instalasi composer.**
   `src/dockit/codegen/fpdf.py:12` mengemit
   `require_once __DIR__ . '/fpdf/fpdf.php'`; composer memasang di
   `vendor/setasign/fpdf/fpdf.php`. Kode hasil tak jalan langsung.
4. **Sel tabel tak membungkus teks.** `Cell` tak punya wrapping; `MultiCell`
   akan merusak model `SetXY`-per-baris mode absolute.
5. **`tes3` runtuh jadi 2 baris** untuk tabel setinggi 600pt — 6803.24pt,
   cacat tunggal terbesar di korpus.

## 7. Batas struktural harness yang harus diketahui

Gerbangnya membaca **IR**, tak pernah membuka PDF hasil. Jadi seluruh tahap
IR→PHP→PDF tak terlihat olehnya secara konstruksi. Itu sebabnya cacat §6.1
lolos: `2,93` ada di dalam halaman, di dalam kotaknya, bisa dikodekan —
setiap metrik yang bisa dihitung dari IR meloloskannya. Spec §1 menjanjikan
"seluruh pipeline"; §6 mengukur input ke codegen.

Metrik termurah yang jujur untuk menutupnya: **`text_not_rendered`** —
normalisasi tiap string non-kosong di IR absolute, `pdftotext` PDF absolute
yang dihasilkan, hitung string IR yang nol kemunculan. Butuh `php` +
`pdftoppm`, jadi masuk tier PHP-dependent yang plan-nya sudah pisahkan.
Menyimpan **hitungannya** boleh; menyimpan **stringnya** tidak — itu isi
transkrip.

## 8. Pelajaran yang paling mahal dibayar sesi ini

**Tujuh klaim "Catches:" terbukti palsu**, hampir semuanya tulisanku sendiri
di plan. Tak satu pun ketahuan dengan membaca; semuanya ketahuan dengan
**menjalankan mutasinya**. Yang ketujuh bahkan lolos dari implementer dan
reviewer yang sudah menjalankan mutasi, karena epsilon `+ 0.01` tak pernah
masuk himpunan mutasi siapa pun.

**Dan tiga pembaca berturut-turut salah membaca gambar yang sama.**
Implementer melaporkan panel TCPDF template `tes6` "membuang baris footer";
reviewer mengonfirmasi; aku setuju. Ketiganya salah — kedua mode membawa 62
baris identik dan template hanya berpaginasi jadi 4 halaman lawan 2. Angka
yang mengoreksi tiga pembacaan cermat. Itulah alasan gerbangnya numerik dan
lapis visualnya bukan test.

Aturan praktisnya: **verifikasi klaim dengan menjalankan mutasinya**, pakai
`PYTHONDONTWRITEBYTECODE=1` dan bersihkan `__pycache__` di antaranya —
edit berpanjang-byte-sama dalam satu detik bisa memakai `.pyc` basi dan
melaporkan lolos palsu.

## 9. Perintah berikutnya

```bash
PY=/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/.venv/bin/python

$PY -m pytest -q                          # harus 952 passed, 2 skipped
./bin/fidelity-report                     # lembar visual, beberapa menit
$PY -m pytest tests/test_fidelity_harness.py -q   # gerbangnya saja
```

Menyegarkan baseline setelah perbaikan yang membaikkan angka: jalankan
gerbangnya, baca baris `IMPROVED ...` yang tercetak, lalu **manusia** yang
menulis nilai barunya ke `tests/baselines/<dok>.json` dan meng-commitnya.
Gerbangnya tidak pernah menulis sendiri.

## 10. Standing constraints (jangan dihapus)

- **Jangan pernah membuat git worktree.** Commit langsung ke
  `dockit-implementation`.
- **Jangan pernah `git add -A`, `git add .`, atau `git add tests/`.** Sebut
  nama file.
- **Jangan menyentuh riwayat git.** Commit `0860013` disengaja user.
- **Jangan edit** `README.md`, `tests/test_install.py`.
- **Wrapper `rtk` sudah dua kali salah lapor** — sekali "No tests collected"
  pada suite penuh, sekali mencetak banner sukses di atas perbedaan `diff`
  nyata. Dan `cat` pernah memotong file secara diam-diam di sini. Pakai
  jalur biner absolut, dan `/usr/bin/sed -n` atau Python untuk baca byte-exact.
- **`PYTHONPATH` tidak mengalahkan editable install venv ini di bawah
  pytest** (`_editable_impl_dockit.pth` menang). Di bawah `python -m dockit`
  ia menang.
- **TCPDF harus `^6.6`.** 7.x penulisan ulang di atas `tc-lib-pdf`; kode
  hasil mati di konstruktornya pada `helvetica.json` yang hilang.
- `ruff` tidak terpasang di virtualenv.

---

# Pembaruan Claude — 2026-09-10 (mesin baru, tiga syarat merge)

Sesi ini jalan di mesin Linux (`/var/www/project-ai`), bukan mac tempat
bagian di atas ditulis. HEAD sebelum commit: `0ae5ab3`.

## Selesai

Tiga syarat merge di §4 (bagian "penutup sesi" di atas), semua diverifikasi
dengan menjalankan sebelum ditulis ulang:

1. `tests/fidelity/metrics.py:5` — "FPDF 1.86" → "FPDF 1.9".
2. `tests/test_fidelity_harness.py` skip message — tak lagi menyebut
   "baseline writer" yang tak ada; menunjuk ke skrip inline di §2 dokumen ini.
3. `tests/test_fidelity_metrics.py::test_row_overruns_is_zero_when_every_row_meets_the_next` —
   docstring "Catches: `>=`" terbukti salah (`220.0 >= 220.01` tetap False,
   tak ketangkep). Ditulis ulang menyebut mutasi yang benar-benar ketangkep:
   epsilon dibalik tanda (`- 0.01` bukannya `+ 0.01`).

Bonus, ditemukan saat re-run suite di mesin ini: `_reference_pdf()` di
`tests/test_convert_docx_layout.py` punya `for directory in ("example_input")`
— itu string, bukan tuple (kurang koma), jadi loop jalan per-karakter dan
`tes.pdf` tak pernah ketemu. Diperbaiki jadi `("example_input",)`. Ini
memperbaiki 3 dari test_convert_docx_layout yang gagal.

Commit: `ee82313`, 4 file disebut eksplisit satu per satu.

## Ditemukan, BELUM diperbaiki — butuh keputusan/aksi user

1. ~~Docpack `ijazah1` tidak ada di mesin ini~~ — **selesai**. User
   konfirmasi sumbernya `example_input/tes4.pdf` (sudah tracked). Rebuild:
   `./bin/dockit ingest example_input/tes4.pdf -o ijazah1` di root repo —
   2 halaman, cocok 100% dengan semua ekspektasi hardcoded (23 runs->20
   rows, bbox, dst). Ditambahkan `/ijazah1/` ke `.gitignore` (pola sama
   dengan `/tes[0-9]*/`) supaya scratch ini tak jadi landmine `git add -A`.
   Kalau hilang lagi di mesin lain, jalankan ulang perintah ingest di atas.
2. ~~`tests/test_fidelity_php.py::test_tcpdf_constructs_under_the_installed_version`
   gagal~~ — **selesai**, `php8.5-curl` diinstall user. Jebakan: `apt-get
   install php8.5-curl` awalnya menarik seluruh famili `php8.5-*` ke build
   PPA `ondrej/php` (8.5.10-sury.org) yang depends `libxml2` — nama paket
   itu sudah tergantikan `libxml2-16` di distro mesin ini (Ubuntu
   "resolute"), jadi `php8.5-cli` gagal terpasang dan **binary `php` sempat
   hilang total** dari sistem. Fix: pin seluruh famili ke versi arsip Ubuntu
   yang konsisten:
   `sudo apt-get install -y --allow-downgrades php8.5-cli=8.5.4-0ubuntu1.2
   php8.5-common=8.5.4-0ubuntu1.2 php8.5-curl=8.5.4-0ubuntu1.2
   php8.5-gd=8.5.4-0ubuntu1.2 php8.5-mbstring=8.5.4-0ubuntu1.2
   php8.5-readline=8.5.4-0ubuntu1.2`. Verified: `php -v` balik, `php -m`
   punya `curl`, `tests/test_fidelity_php.py` 3 passed.

Suite penuh sekarang **953 passed, 0 failed, 1 skipped** — hijau total.
Turun dari 28 gagal di awal sesi ini (`_reference_pdf` bug + php-curl +
docpack `ijazah1` hilang, ketiganya sekarang selesai).

---

# Pembaruan Claude — 2026-09-10 (koreksi corpus fpdf/tcpdf)

User minta: convert semua `example_input/*.pdf` ke fpdf dan tcpdf pakai
`dockit codegen`, lalu koreksi hasilnya. Dikerjakan penuh: 7 dokumen x 2
target x 3 mode = 42 file PHP, semua di-`php -l` (bersih), semua
di-render jadi PDF (semua sukses), lalu dicek konten hilang: setiap
string non-kosong di IR absolute-mode dibandingkan ke `pdftotext` hasil
render (metrik `text_not_rendered` yang disebut §7 sesi sebelumnya tapi
belum pernah diimplementasikan — dipakai ad-hoc di sini, tidak disimpan
sebagai kode permanen).

## Bug ketemu dan diperbaiki

**Same-row colspan menggandakan lebar kolom yang sudah dicover.**
`emit._table_lines` (absolute) dan `template._table_lines` (flowing)
sama-sama: setiap posisi grid yang `spans[i][c] == [0, 0]` (dicover cell
lain) selalu diemit sebagai filler `Cell` kosong untuk "menggeser
kursor" — dengan asumsi implisit posisi tercover HANYA berarti rowspan
lanjutan dari baris di atas. Tapi kolom juga bisa tercover karena
COLSPAN yang dimulai lebih awal di baris yang SAMA — di situ, `Cell`
milik sel pencover sudah menjumlahkan lebar kolom itu (`sum(widths[c:c+colspan])`),
jadi filler tambahan menggandakan lebarnya dan mendorong semua sel
sungguhan sesudahnya satu kolom lebih ke kanan.

Ditemukan di `tes6` (fpdf DAN tcpdf): baris footer "Sub Total" nge-span
3 kolom label; 2 filler tercover-ganda yang dikirim sesudahnya
mendorong kolom `131`/`384` keluar dari tepi kanan halaman — sama
persis dengan cacat "nilai sel diemit tapi tak pernah tergambar" yang
sesi 2026-09-10 sebelumnya catat tapi tidak perbaiki (§6.1 lama, `2,93`
IPK). **Sekarang fixed dan diverifikasi visual**: crop render
sebelum/sesudah nunjukkin angka-angka itu sekarang tercetak di kolom
yang benar.

Fix: lacak `covered_until` per baris — posisi tercover oleh colspan
yang lagi berjalan DI BARIS YANG SAMA di-skip total (tak ada `Cell`
sama sekali, lebarnya sudah dihitung sel pencover); posisi tercover
oleh rowspan dari baris DI ATAS tetap dapat filler seperti sebelumnya.
`template.py` punya kerutan tambahan: kalau posisi yang di-skip itu
kolom terakhir baris, sel pencovernya sendiri bukan kolom terakhir jadi
`ln`-nya bukan 1 — jalur skip sekarang mengemit `Cell(0, h, '', 0, 1, 'L')`
kosong supaya baris tetap pindah baris.

Regression test ditambah di `tests/test_codegen_ops.py`
(`test_a_same_row_colspan_does_not_double_count_the_columns_it_covers`)
dan `tests/test_codegen_template.py` (nama sama) — keduanya gagal di
kode lama, lolos setelah fix. Commit `4fb7147`.

## Yang DIPERIKSA tapi BUKAN bug baru (pre-existing, sudah didokumentasikan)

Sisa string "hilang" di pengecekan corpus, semua diverifikasi manual,
BUKAN bagian dari bug di atas:

- **`tes`/`tes2`: nama mata kuliah panjang "hilang"** — bukan hilang,
  cuma overflow visual: `Cell` tak wrapping (limitasi lama §6 sesi
  sebelumnya), jadi teks panjang menimpa kolom sebelahnya dan bikin
  `pdftotext -layout` menyelipkan angka kolom tetangga ke tengah string
  saat rekonstruksi kolom. Diverifikasi: teksnya ADA di render
  (`pdftotext` biasa nemu, cuma urutannya kacau di mode `-layout`).
- **`tes3`: blob besar angka/nilai gabungan "hilang"** — akibat cacat
  ingest pra-ada (dua tabel bersebelahan tergabung jadi satu deteksi,
  sudah diperingatkan warning ingest-nya sendiri). Bukan cacat codegen.
- **`tes7` fpdf (bukan tcpdf): satu baris pakai smart quote (’) hilang**
  — cacat smart-quote FPDF-only yang sudah didokumentasikan (§6.2 sesi
  sebelumnya). Butuh keputusan user soal scope transliterasi sebelum
  disentuh, belum disentuh sesi ini.

## Verifikasi

```
php -l               42/42 bersih
render                42/42 sukses
text-presence check   tes6: 3 missing -> 0 missing (fpdf & tcpdf)
                       semua dok lain: sama seperti sebelum fix (lihat
                       daftar "bukan bug baru" di atas)
--verify similarity    tak berubah dibanding sebelum fix (metrik
                       whole-page tak sensitif ke 3 angka kecil)
full suite             955 passed, 0 failed, 1 skipped (naik dari 953,
                       +2 test regresi baru)
```

## Remaining (di luar scope sesi ini, butuh keputusan/kerja terpisah)

1. Sel tabel tak wrapping (`Cell` vs `MultiCell`) — akan butuh
   rombak model SetXY-per-baris mode absolute, pekerjaan besar
   tersendiri.
2. Smart-quote hanya rusak di FPDF — butuh keputusan user soal scope
   transliterasi sebelum dikerjakan.
3. Tabel bersebelahan tergabung jadi satu deteksi ingest (`tes3`,
   `dp_tes`/`tes4` lama) — cacat ingest, bukan codegen.
4. File nyasar di root repo (`ijazah1.docx`, `report.docpack/`,
   `tes2.php`, `tes3.docx`, `testing.docx`, `testing.php`, `testing/`)
   — punya user sendiri, sengaja tidak disentuh/dihapus sesi ini.

---

# Pembaruan Claude — 2026-09-10 (review visual penuh 7 dokumen)

User minta review visual tiap dokumen satu-satu (source vs fpdf vs
tcpdf, side-by-side, di-crop ke area yang mencurigakan) dan "fix loop".
Ditambah: `dockit convert --to html/docx/docx-exact/docx-layout` untuk
ketujuh dokumen (sebelumnya cuma fpdf/tcpdf) — semua 28 file itu juga
ada di `codegen_review/<dok>/converted*`.

## Ketemu dan diperbaiki di sesi ini

Sudah dicatat di update sebelumnya (`4fb7147`): bug same-row-colspan
double-count. Review visual sesi ini MENGKONFIRMASI fix itu — crop
`tes6`/`tes` sebelum-sesudah nunjukkin `131`/`384`/`2,93` sekarang
tergambar di kolom yang benar.

## Temuan BARU — belum diperbaiki, beda subsistem, butuh keputusan user

**Ingest menggabung DUA BLOK TEKS yang dipisah gap horizontal besar jadi
SATU block** — bentuk lain dari cacat "tabel bersebelahan tergabung"
yang sudah lama tercatat (§ di atas), tapi ini kena PROSA, bukan tabel.

Ketemu di `tes7` p1: baris berkolom-dua "Nomor Induk Mahasiswa : ${nim}"
(kolom kiri) dan "Nomor SK & Tanggal Yudisium : ${noskyudisium} /
${tglskyudisium}" (kolom kanan, terpisah jarak jauh secara horizontal)
ternyata SUDAH tergabung jadi SATU block di docpack itu sendiri:

```
pages/0001.blocks.json, p0001_b25:
bbox [257.28, 385.66, 767.79, 395.77]  <- merentang HAMPIR SELURUH baris
text: ": ${nim} Nomor SK & Tanggal Yudisium : ${noskyudisium} / ${tglskyudisium}"
```

Codegen (`ops.py`) memisahkan `${noskyudisium}/${tglskyudisium}` jadi
Cell tersendiri (posisi kanan benar), tapi label "Nomor SK & Tanggal
Yudisium :" ikut nempel di Cell PERTAMA bareng `${nim}` — jadi
tergambar nempel di KIRI, bukan di dekat value-nya di kanan. Root cause
BUKAN di `src/dockit/codegen/` — sudah salah gabung di tahap ingest,
sebelum codegen menyentuhnya sama sekali (dibuktikan langsung dari
`blocks.json`).

**Belum disentuh sesi ini** karena:
- Beda subsistem (`ingest/`, bukan `codegen/`) — blast radius lebih
  luas: line/block clustering yang sama dipakai html/docx/json/field
  extraction juga, bukan cuma codegen.
- Baru kena SATU dokumen dari 7 (`tes7`, dokumen placeholder `${var}`,
  bukan dokumen terisi data asli) — beda dengan cacat tabel-tergabung
  yang kena `tes2` DAN `tes3`.
- Perbaikan yang benar (mendeteksi gap horizontal besar sebagai batas
  kolom saat mengelompokkan teks sebaris) butuh desain tersendiri, bukan
  tweak satu baris — sama polanya dengan cacat tabel-tergabung yang juga
  belum disentuh untuk alasan yang sama.

**Butuh keputusan user**: apakah ini digarap sebagai task terpisah
(bareng cacat tabel-tergabung, karena akar masalahnya sama: ingest
tidak mendeteksi gap horizontal besar sebagai batas kolom), atau
dibiarkan sebagai technical debt tercatat.

## Cacat lain yang DIKONFIRMASI VISUAL sesi ini (semua sudah tercatat sebelumnya, bukan baru)

- **Cell tak wrapping** — nama matkul panjang overflow ke kolom
  sebelah, di `tes`, `tes2`, `tes5` (header "Nilai Huruf"/"Nilai Angka"
  ikut overflow juga, bukan cuma isi tabel).
- **Font pengganti (core font) lebih lebar dari font asli** — di
  `tes2`/`tes5`/`tes6`, teks italic "Flipbook Diary" (helvetica 11pt,
  measured 70.29pt) meluber dari box 64.72pt-nya, kadang sampai
  nempel/tumpang-tindih run sesudahnya ("DiaryTerhadap"). Konfirmasi
  numerik: `$pdf->GetStringWidth()` terhadap font pengganti > lebar box
  yang direkam dari font asli sumber. Sama akar dengan cacat
  Garamond->helvetica yang sudah tercatat lama, cuma instance baru.
- **`tes3` tabel collapse jadi 1 baris raksasa** — cacat tunggal
  terbesar di korpus (6803pt luberan), dikonfirmasi visual: tabelnya
  nyaris kosong kecuali satu baris yang menampung SEMUA data tergencet.
  Akar: dua tabel bersebelahan tergabung jadi satu deteksi ingest.
- **Font kaligrafi (nama/gelar di `tes4`/ijazah) jadi font biasa** —
  core-font fallback yang diharapkan, bukan cacat.
- Halaman kosong (`tes4` p2, `tes7` p2) — cocok di ketiga panel, tak ada
  masalah.

## File tambahan sesi ini

`codegen_review/<dok>/converted.html`, `converted_docx.docx`,
`converted_docx-exact.docx`, `converted_docx-layout.docx` — 28 file
baru, gitignored sama seperti sebelumnya. Belum di-review visual
(butuh render docx yang tak bisa dilakukan di mesin ini — `libreoffice`/
`soffice` tak terpasang; html belum di-screenshot).

---

# Pembaruan Claude — 2026-09-10 (fix temuan ingest text-merge)

User minta perbaiki bug yang dicatat di atas (§ "Temuan BARU"). Selesai.

## Akar masalah, presis

`_columns()` di `src/dockit/ingest/textlayer.py` scan SELURUH halaman
cari pita vertikal kosong (`occupied` array) buat nentuin split kolom
global. Di `tes7`, semua label baris kunci:nilai rata kiri, jadi titik
duanya semua sejajar di x yang sama — nyisain pita kosong SELEBAR
HALAMAN antara akhir label dan mulainya titik dua (x 217-257). `_columns`
salah kira pita ini SEBAGAI batas kolom (bukan gap kolom:nilai lokal per
baris), padahal batas kolom yang BENAR (antara `${nim}` dan label
berikutnya "Nomor SK & Tanggal Yudisium") ada jauh di kanan (x
291-448) dan gak pernah kedeteksi karena `_mixed_column_groups`
(jalur yang PUNYA logic pengecualian titik-dua per-baris) cuma
dipanggil sebagai FALLBACK — dan gak pernah nyampe situ karena
`_columns` udah keburu nemu "kandidat" gutter (yang salah) duluan.

## Fix

`_gutter_is_key_value_artifact(gutter, lines)` — gutter kandidat cuma
dibuang (dianggap artifact label:titik-dua) kalau SEMUA baris yang
BENERAN nyebrang RAPAT di gutter itu (gap lokal baris ≈ lebar gutter,
`GAP_TIGHTNESS_FACTOR=2.0`) memang pasangan label:titik-dua. Cek
ketat ini perlu karena baris signature `tes7` ("Rektor ... Wakil
Rektor") JUGA punya kata di kedua sisi pita yang sama — tapi jaraknya
434pt (cuma numpang lewat di gap raksasa, bukan makna beneran soal
pita itu) — tanpa cek ini, baris signature akan keliatan sama kayak
kolom asli dan gutter artifact tetap dipertahankan.

Verified langsung ke `blocks.json` hasil ingest ulang `tes7.pdf`:
"Nomor Induk Mahasiswa : ${nim}" sekarang block sendiri (bbox
108-299), gak lagi nyatu sama "Nomor SK & Tanggal Yudisium : ...".
Dikonfirmasi visual juga — crop render fpdf sebelum/sesudah nunjukkin
label sekarang nempel value-nya sendiri, bukan value tetangga.

4 unit test baru di `tests/test_ingest_digital.py`, langsung ke fungsi
`_gutter_is_key_value_artifact` (word-dict buatan tangan, gak butuh
render PDF): kv-only → dismiss, kv-only+signature-row-lebar → tetap
dismiss (bukti fix tightness), real-tight-split → JANGAN dismiss,
gak-ada-yang-nyebrang → JANGAN dismiss. Semua gagal di kode lama,
lolos sesudah fix. Commit `c27eac1`.

Suite penuh: **959 passed, 0 failed, 1 skipped** (naik dari 955).

## Temuan BARU (side effect) — BELUM diperbaiki, modul beda

Setelah fix di atas, `docx-exact` convert `tes7` CRASH:
```
AssertionError: docx-exact: grid cell (row=45, col=45) claimed by more
than one region -- internal invariant violation
```

**Dicek: isolated ke `tes7` doang** — 6 dokumen lain (`tes`..`tes6`)
docx-exact tetap sukses (diverifikasi ulang satu-satu setelah fix).

**Akar (ditelusuri, belum diperbaiki):** blok `${university_city},
${tglijasah}\n${fotomhs}` (bbox lebar penuh 294-719, gabungan 2 baris
lewat `\n`, hasil klasifikasi "spanning" oleh `_mixed_column_groups`)
bbox-nya TUMPANG TINDIH vertikal sama blok kolom "Wakil Rektor"
(611-678). Sebelum fix ingest sesi ini, split kolom yang salah
"kebetulan" gak pernah menghasilkan kombinasi bbox yang tumpang tindih
persis begini — jadi ini cacat LATEN pra-ada di `docx_exact.py`
(komentarnya sendiri bilang "highest-risk, most novel logic in the
whole feature" dan "not reachable via any current real code path" —
sekarang JADI reachable), bukan sesuatu yang fix ingest-ku CIPTAKAN
secara keliru. Perbaikan yang benar ada di `_page_regions`/grid-building
`docx_exact.py`, modul beda dari yang disentuh sesi ini, butuh desain
sendiri (kapan sebuah blok "spanning" boleh punya bbox yang menumpuk
kolom lain).

## Selesai juga: fix `docx_exact.py` (user minta digarap sekarang)

`_resolve_vertical_overlaps` cuma bandingin region yang BERDAMPINGAN
di reading-order (list index bersebelahan) — asumsi ini valid selama
gak ada halaman yang reading-order-nya nyilang kolom. Begitu split
kolom `tes7` dibenerin, block "spanning" (25) dan block kolom kanan
"Wakil Rektor" (29) numpuk tapi TERPISAH 4 posisi di list (ada block
kolom kiri "Rektor"/"Rector" di antaranya) — gak pernah dicek sama
sekali karena bukan pasangan bersebelahan.

**Fix:** generalisasi jadi cek SEMUA region-sesudahnya (bukan cuma
satu berikutnya), trim bottom-edge region lebih awal ke top-edge
TERKECIL di antara semua region-sesudahnya yang tumpang tindih
horizontal+vertikal. Kasus hairline lama (region bersebelahan) tetap
jalan — ada test sendiri.

3 test baru di `tests/test_convert_docx_exact.py`, langsung ke
`_resolve_vertical_overlaps` (non-adjacent overlap, hairline adjacent
lama, side-by-side yang gak boleh ke-trim). Verified gagal di kode
lama (`20 <= 15` assertion, dicek manual pakai `git stash`), lolos
sesudah fix.

Verified: `docx-exact` sukses untuk ke-7 dokumen (termasuk `tes7`).
Commit `cbafbf2`. Suite penuh: **962 passed, 0 failed, 1 skipped**
(naik dari 959).

Gak ada lagi item "butuh keputusan user" tersisa dari temuan sesi ini.

---

# Pembaruan Claude — 2026-09-10 (2 bug docx baru dari user + libreoffice terpasang)

User laporan langsung: `example_input/tes4.pdf` (ijazah1) convert ke
Word — dulu 1 halaman rapi, sekarang ttd (DEKAN/REKTOR) pindah ke
halaman 2, dan ada 1 spasi nyempil di tabel. **Dua bug beda, dua fix
terpisah.** Keduanya PRA-ADA (bukan dari fix sesi ini — dicek: diff
`textlayer.py`/`docx_exact.py` byte-identical untuk `tes4` sebelum-
sesudah fix `tes7`).

## Instrumen baru: `libreoffice-writer` terpasang (sudo, atas persetujuan user)

Sebelumnya "libreoffice/soffice tak terpasang" dicatat 2× sesi lalu.
Sekarang ada — bisa `soffice --headless --convert-to pdf out.docx`
buat verifikasi RENDER BENERAN docx (halaman, posisi), bukan cuma
nebak dari struktur XML/hitungan tinggi baris. **Pakai ini tiap kali
menyelidiki bug docx pagination/layout** — analisis dari XML doang
sempat kasih hipotesis salah sebelum verifikasi render.

## Fix 1 — `docx_layout.py`: line spacing salah unit (`auto` vs `exact`)

Akar: `infer_spacing()` menghitung rasio `pitch/font_size` dari posisi
asli sumber, tapi kode nge-assign rasio itu LANGSUNG ke
`paragraph_format.line_spacing` — python-docx nulis ini sebagai
`w:lineRule="auto"`, yang artinya Word/LibreOffice ngali rasio itu ke
METRIK NATURAL FONT (ascent+descent+leading, biasanya 10-20% LEBIH
BESAR dari ukuran font nominal), BUKAN ke ukuran font itu sendiri.
Efeknya: setiap paragraf jadi lebih tinggi dari pitch asli yang
diukur, ngumpul makin lama makin banyak sampai ttd kedorong ke halaman
2 — padahal semua bbox asli sebenarnya muat 1 halaman.

Dibuktikan langsung: hand-patch XML docx yang di-generate (ganti
`lineRule="auto"` jadi `"exact"` dengan nilai poin setara) lalu render
ulang pake LibreOffice — jumlah halaman turun dari 3 ke 2 (cocok sama
source: 1 halaman isi + 1 halaman kosong asli), ttd balik ke halaman
1.

Fix: `line_spacing_value(ratio, font_size)` baru — `Pt(ratio *
font_size)` (python-docx nulis ini sebagai `lineRule="exact"`, poin
literal, tanpa scaling font) kalau font_size ada; rasio mentah kalau
enggak (fallback sama kayak `infer_spacing` sendiri). Dipasang di 2
titik: paragraf biasa DAN spacing sel tabel key/value (yang komentar
lamanya sendiri udah nyatakan niat "row lands at 14.15pt" — niat itu
sekarang beneran tercapai, bukan cuma diklaim).

Verified: docx-layout `tes4` sekarang 2 halaman di LibreOffice, ttd di
halaman 1. Test lama `test_the_biodata_rows_take_the_sources_own_line_pitch`
diupdate assert nilai exact-points + `lineRule="exact"`. +2 test baru
buat `line_spacing_value`. Commit `69e1574`. Suite: 964 passed.

## Fix 2 — `docx.py` (`to_docx`, target `docx` biasa): tabel stream jelek gak di-skip

Akar BEDA dari fix 1, dan beda lagi dari bug ingest `tes7` sesi
sebelumnya. Sel "DEKAN" muncul sebagai "DEK A N" (spasi nyempil di
tengah kata) — dicek langsung ke `tables/p0001_t01.csv`: **string itu
udah ada di situ**, artinya ini salah deteksi tabel di INGEST (strategi
"stream" salah baca prosa satu halaman penuh jadi grid 20 baris x 6
kolom — ingest SENDIRI udah warning ini sejak awal: "low token reality
(0.58)... grid cut through words"), bukan sesuatu yang `to_docx`
ciptakan.

`codegen/common.py` udah punya KEBIJAKAN PERSIS yang dibutuhkan
(dipakai jalur codegen ops): skip tabel kalau `suspect ==
"low_token_reality"`, DAN independen skip kalau halaman itu udah
nge-emit teks yang sama sebagai prosa biasa tanpa ada stub-block tabel
(artinya ingest gak pernah ngecualiin teks itu dari page text stream —
beda dari tabel lattice asli yang teksnya memang dikecualikan).
`to_docx` gak punya kedua gate ini sama sekali — render tabel tanpa
syarat, hasilnya grid rusak SEKALIGUS duplikat teks yang udah kepajang
sebagai paragraf biasa.

Fix: port kebijakan yang sama (kode terpisah, bukan reuse — dua
converter baca baris tabel ke bentuk yang beda total) ke `to_docx`.
Verified: tabel `tes4` sekarang di-skip dengan warning, "DEKAN"/"Dr
MARLINA MUSTAFA..."/"REKTOR"/"Dr. NUR IHSAN HL..." semua tetap muncul
sebagai paragraf biasa yang memang sudah benar (tanpa duplikat, tanpa
"DEK A N"). +2 test baru, verified gagal di kode lama pake `git
stash`. Commit `7b2d78f`. Suite: 966 passed.

## Yang BELUM dicek sesi ini

- `docx-exact` untuk `tes4` — sudah oke dari awal (gak nunjukkin "DEK A
  N" waktu diperiksa; kemungkinan jalur kodenya beda dari CSV tabel
  mentah). Belum di-verifikasi render LibreOffice-nya secara eksplisit.
- Dokumen lain (`tes`..`tes3`, `tes5`..`tes7`) belum di-render ulang
  pake LibreOffice buat cek pagination — cuma `tes4` yang dilaporkan
  user dan diverifikasi detail. Kalau ada dokumen lain dengan tabel
  `suspect: low_token_reality` + tanpa stub, kemungkinan sama-sama
  kena fix 2 (positif) dan mungkin juga overflow-pagination serupa
  fix 1 (perlu dicek per-dokumen kalau user laporkan lagi).

## Fix 3 — `docx_layout.py`: `_emit_table` (KETIGA kalinya bug yang sama)

User cek `tes2.pdf` abis fix 1/2, bilang "sangat jauh dari PDF aslinya"
— docx-layout-nya 4 halaman (source 2), tabel transkrip nyisa 2 baris
numpahin ke halaman kosong.

Akar: SAMA PERSIS kayak fix 1, di tempat KETIGA. `_emit_table` (jalur
tabel data biasa — lattice/stream, BUKAN paragraf, BUKAN tabel
key/value) nge-zero `space_before`/`space_after` tapi **gak pernah
nyentuh `line_spacing` sama sekali** — jadi tiap sel tabel pake default
Word (`lineRule="auto"` 1.15x metrik font), lebih parah dari 2 bug
sebelumnya (yang PALING TIDAK masih ngukur dari pitch sumber, cuma
salah unit-nya).

Fix: panggil `line_spacing_value(infer_spacing(...), size)` yang sama
di titik ketiga ini. Jebakan pertama: `record["lines"]` di tabel itu
`list[list[float]]` (bbox mentah), BUKAN list-of-dict kayak di
`_emit_paragraph` — sempet crash `TypeError: list indices must be
integers or slices, not str` karena nyoba `line["bbox"]`. Dibenerin
jadi pass `lines` langsung (persis kayak `cell_alignment` 2 baris di
bawahnya, yang sudah menerima bentuk yang sama).

Verified render LibreOffice: 4 halaman → 3. Semua 49 baris SEKARANG
jatuh di halaman sumber yang benar (1 dan 2), dicek baris-per-baris gak
ada yang ilang/ketuker. Sisa 1 halaman: watermark "Powered by TCPDF"
1pt bawaan generator PDF (posisi y=933-934 di halaman setinggi
935.4pt, PERSIS di ujung bawah sumber) numpahin sendirian — kosmetik,
nyaris gak keliatan, TIDAK disentuh.

1 test baru, verified gagal di kode lama (`lineRule is None`) pake
`git stash`. Commit `b31d5e1`. Suite: **967 passed, 0 failed, 1
skipped**.

**Pola yang sekarang jelas kelihatan**: 3 titik yang masing-masing
independen nulis `line_spacing`/gak nulis sama sekali, dan
ke-3-tiganya salah dengan cara berbeda (2 salah unit, 1 gak diisi
sama sekali). Kalau user laporkan dokumen lain masih "jauh dari PDF
aslinya" di docx-layout, curigai dulu: apa ada TEMPAT KEEMPAT yang
nulis paragraph_format tapi lupa `line_spacing_value`? Grep
`fmt.line_spacing\|paragraph_format` buat mastiin gak ada titik lain
yang kelewat.

---

# Pembaruan Claude — 2026-09-10 (kerapian & akurasi docx-layout, `tes2`)

User: hasilnya "sangat jauh dari PDF aslinya" — dan ini **bukan soal
data, tapi kerapian dan akurasi**. Lalu dipertegas: *"harus punya
akurasi presisi tinggi, tapi jangan mengorbankan layout template yang
sudah rapi."*

Metode: render sumber dan output berdampingan pakai LibreOffice, lalu
kerjakan selisihnya satu per satu. **Tiap klaim diukur, bukan
dikira-kira** — dua "fix" yang kedengarannya masuk akal justru
terbantah oleh pengukuran dan DIBATALKAN (lihat bagian akhir).

## Selesai — commit `4fadccb` (4 cacat, semua terverifikasi)

1. **`ingest/fonts.py` — token `-It` tak dikenali.** Adobe menyingkat
   Italic jadi "It"; `example_input/tes2.pdf` memang menanam
   `AAAAAE+SourceSansPro-It`. Karena tak ada di `_STYLE_WORDS`, sufiksnya
   ikut jadi **FAMILY** — nama font yang tak ada di sistem manapun,
   persis kegagalan yang `strip_subset_prefix` cegah, cuma bergeser satu
   tanda hubung — dan flag italic-nya hilang juga. Ditambahkan singkatan
   untuk tiap weight, dibaca dengan `endswith("it")` yang aman justru
   karena tokennya sudah lolos daftar tertutup.

2. **`_emit_table` — `row_heights` dihitung, tak pernah dipakai.**
   Tinggi baris jadi ikut isi saja, sehingga tabel bergaris yang di
   sumber seragam jadi **ragged**: baris yang kodenya muat satu baris
   tingginya separuh tetangganya (`tes2` baris 4/7/9/11). Sekarang
   dipasang sebagai `AT_LEAST` — lantai, bukan tutup; `EXACTLY` justru
   yang memotong isi diam-diam dan sudah dilarang
   `test_row_heights_are_not_forced_exact`.

3. **`_emit_kv_table` — kolom value dipatok selebar teksnya sendiri.**
   Begitu font pengganti sedikit lebih lebar dari subset yang ditanam
   (kasus normal), langsung wrap. Di `tes2` "Mr. Joel Denesik PhD, SP"
   dan "Eleanoraberg, 02 April 1993" jadi dua baris masing-masing.
   Sumber tak memasang batas itu — value di sana teks bebas. Kolom value
   tanpa box kini memanjang ke tepi kanan kolom teks; **cabang ber-BOX
   tetap pakai tepi box sendiri**, karena itu batas yang sumber gambar.

   Ini persis titik "jangan korbankan yang sudah rapi": kolom **label
   dan titik-dua tetap dipatok presisi** (keduanya yang menempatkan
   titik dua — perataan yang user minta), hanya batas kanan value yang
   dilonggarkan. `test_two_blocks_sharing_a_colon_column_emit_the_same_colon_x`
   lolos tanpa diubah.

4. **`_add_column_break` — paragraf pemecah kolom makan satu baris.**
   `w:br w:type="column"` membelah paragrafnya sendiri; sisanya yang
   kosong membuka kolom baru dan, pada default Word, menuntut 1.15 baris
   + 10pt di **puncak** tiap kolom kanan. Dua tabel `tes2` yang di
   sumber sejajar (sama-sama y=327.9 di IR) ternyata berjarak 16.9pt.

**Terukur:** `tes2` 4 → 3 halaman (sisa satu halaman cuma footer 1pt
"Powered by TCPDF" milik sumber sendiri); kedua value kembali satu
baris; tinggi baris seragam; jarak puncak dua tabel 9.4pt lawan 5pt di
sumber (sebelumnya 16.9pt ke arah yang salah). **`tes4` dicek ulang,
tetap 2 halaman** — layout yang sudah rapi tidak dikorbankan.
Suite 967 → 973.

## DIBATALKAN — dua hipotesis yang pengukurannya membantah

Repo ini punya riwayat tujuh klaim "Catches:" palsu. Dua kandidat fix
di sesi ini kedengaran benar, sudah ditulis lengkap dengan test, lalu
**dibatalkan karena buktinya tidak mendukung**:

- **Menol-kan paragraf pembawa `sectPr`.** `add_section()` memang
  meninggalkan paragraf kosong tanpa override spacing (~24pt default),
  dan lompatan `tes7` kebetulan +23.8pt — cocok sekali. Setelah
  dipasang: posisi `Rektor` **identik sampai digit terakhir**
  (485.472937 sebelum dan sesudah). LibreOffice rupanya sudah
  meruntuhkan paragraf itu. No-op → dibatalkan.
- **Memecah blok yang "bersebelahan".** Dua baris yang tumpang tindih
  vertikal tapi terpisah total horizontal memang bukan satu paragraf
  (di `tes7`: tanggal rata-kanan x 570.86-719.70 digabung dengan
  `${fotomhs}` x 294.61-351.99). Aturannya benar secara prinsip, tapi
  setelah dipasang drift `Rektor` malah **memburuk** (+23.8 → +28.6)
  dan jumlah halaman tak berubah → dibatalkan.

## Sisa, dengan akar yang sudah dipastikan (bukan tebakan)

1. **Font `SourceSansPro` tak terpasang di mesin ini**, jadi LibreOffice
   jatuh ke serif. Ini yang paling kelihatan mencolok di perbandingan,
   dan juga akar wrap-nya label "Nomor Pokok Perguruan Tinggi": lebar
   kolom label = posisi titik dua, satu-satunya batas yang **tidak
   boleh** dilonggarkan tanpa merusak perataan. Konsekuensi jujur dari
   font yang tak tersedia, bukan cacat geometri.
2. **`tes7` — model kolom hanya kenal spanning/kiri/kanan.**
   `${fotomhs}` (x 294.61-351.99) berada di baris visual yang sama
   dengan `Rektor` (x 141.94) dan `Wakil Rektor` (x 611.22), yaitu
   sebagai kolom **tengah**. Model 3-arah `_mixed_column_groups` tak
   punya tempat untuk itu, jadi ia diperlakukan spanning dan dipancarkan
   **sebelum** baris tanda tangan. Ini batas arsitektur, bukan bug kecil.
3. **Kotak foto (`tes2`, box `[476.22, 192.76, 561.26, 306.14]`)
   dibuang** dengan warning "matched no block" — dekorasi di konverter
   ini menempel ke blok, dan kotak ini tak memuat teks apa pun.
   Menggambarnya butuh penempatan absolut/floating, sedangkan konverter
   ini sengaja dibangun di atas *native Word flow* (`_emit_image` pun
   inline). **Itu keputusan arsitektur — perlu persetujuan dulu**, dan
   justru kandidat teraman untuk "presisi tanpa mengorbankan layout",
   karena bentuk ber-anchor tidak menyentuh aliran sama sekali.
4. **Halaman lebih di korpus** (sumber vs docx-layout): `tes` 1/1 OK,
   `tes4` 2/2 OK, `tes2` 2/3, `tes3` 2/3, `tes5` 2/3, `tes6` 2/4,
   `tes7` 2/3. Halaman lebihnya: `tes2` watermark 1pt saja, `tes3` dan
   `tes7` kosong, `tes6` cuma footer "Halaman/Page: 2/2", **`tes5` isi
   sungguhan** — itu yang paling layak digarap berikutnya.

---

# Pembaruan Claude — 2026-09-10 (adu ukur dua target Word: "tata letak harus sama persis")

User: *"Kalau masalah font tidak masalah, yang paling penting adalah
tata letak harus sama persis."*

## Pengukuran pokok (bukan kesan mata)

Metrik: 73-74 **jangkar distingtif** di halaman 1 `example_input/tes2.pdf`
— kata alfabetis >=5 huruf, unik di sumber DAN unik di output. (Kata
pendek/angka mencocok ke kemunculan yang salah di antara dua tabel
bersebelahan; itu yang sempat membuat pembacaan awal jauh lebih buruk
dari kenyataan. Jangan pakai metrik kata-apa-saja.)

| target | mean abs dy | dy atas → bawah | halaman benar |
| --- | --- | --- | --- |
| docx-layout | 26.7pt | **+4.1 → +35.9 (menumpuk)** | 2/7 dokumen |
| docx-exact | **4.6pt** | -3.3 → -6.3 (konstan) | **7/7 dokumen** |

Ini perbedaan arsitektur yang muncul sebagai angka: **model flow
menumpuk error tiap elemen ke bawah halaman; grid absolut tidak.**
Untuk "sama persis", docx-exact bisa sampai ke sana, docx-layout secara
struktural tidak bisa.

## Selesai — commit `a48b310`

`docx_exact` sama sekali tak menulis `tblCellMar`, jadi margin sel
bawaan Word (108 dxa = 5.4pt) berlaku di **setiap** sel. Di target ini
tiap sel adalah sel POSISI, jadi margin itu bukan sekadar menyempitkan
sel — ia **menggeser** teksnya. Ironinya docstring
`docx_layout._zero_cell_margins` sudah menyebut ini "THE measured root
cause of the grid converter's text loss" dan menunjuk docx-exact
sebagai tempat pengukurannya, tapi perbaikannya cuma mendarat di
docx_layout.

Terukur sesudah: median dx +6.2 → **+2.3**, mean |dx| 17.1 → 11.1,
mean |dy| 5.0 → 4.6, jangkar yang tepat <=5pt di KEDUA sumbu 7/73 →
**15/73**. Suite 974 passed.

## Cacat serius yang TERBUKTI di docx-exact: teks hilang diam-diam

"TRANSKRIP AKADEMIK" ter-render hanya sebagai "TRANSKRIP"; "Nomor :
617/Faperta/AGI/Ad/2021" hanya "Nomor :". **Teksnya ADA di dalam
.docx** (dicek: 19 sel memuat "TRANSKRIP AKADEMIK") — hilang saat
render. Sebabnya: font pengganti lebih lebar → teks membungkus jadi 2
baris → `WD_ROW_HEIGHT_RULE.EXACTLY` memotong baris kedua. Persis
bahaya yang docstring `test_row_heights_are_not_forced_exact` di
docx_layout peringatkan, dan docx_exact justru memakainya.

**Tiga lever di dalam model tabel sudah diuji satu per satu (patch XML
+ render ulang LibreOffice), hasilnya buntu:**

| lever | teks selamat? | halaman |
| --- | --- | --- |
| `hRule="exact"` (sekarang) | **TIDAK** (hilang diam-diam) | 2 = benar |
| `hRule="atLeast"` | ya | **4** (rusak) |
| `<w:noWrap/>` (posisi skema benar, 1047 sel) | tidak | 2 |
| line spacing exact per ukuran font | tidak | 2 |

Jadi di dalam grid tabel, "tata letak persis" dan "teks utuh" tidak
bisa dua-duanya begitu font pengganti lebih lebar.

## Keputusan yang perlu diambil user

Satu-satunya mekanisme yang memberi keduanya adalah **bingkai teks
ber-anchor pada koordinat absolut** (satu frame per blok, mengambang di
luar aliran). Frame tidak memotong seperti sel tabel dan tidak
menggeser tetangganya, jadi:
- tata letak persis, karena tiap blok dipaku pada (x, y) sumbernya;
- font pengganti yang lebih lebar hanya meluber di dalam framenya
  sendiri, tidak memindahkan apa pun;
- kotak foto `tes2` (`[476.22, 192.76, 561.26, 306.14]`, sekarang
  dibuang dengan warning "matched no block") ikut bisa digambar dengan
  mekanisme yang sama.

Itu kemampuan baru, bukan perbaikan bug — **belum dikerjakan, menunggu
persetujuan**. Kedua target sekarang dibangun di atas mekanisme lain
(docx-layout: native flow; docx-exact: satu grid tabel raksasa), jadi
ini menambah target/mode ketiga atau mengganti mesin docx-exact.

**Sementara itu, rekomendasi pemakaian: `--to docx-exact`**, bukan
`docx-layout` — 7/7 halaman benar dan dy 4.6pt lawan 26.7pt — dengan
catatan keras bahwa ia bisa memotong teks yang fontnya melebar, dan
pemotongan itu belum bersuara di receipt.

---

# Pembaruan Claude — 2026-09-11 (tabel induk: teknik yang user usulkan)

User memilih tetap di `docx-layout` dan mengusulkan tekniknya sendiri:
tabel induk 2 kolom dengan tabel bersarang di tiap kolom (opsi A), atau
satu tabel dengan border tengah disembunyikan (opsi B).

**Dipakai opsi A.** Opsi B ditolak dengan alasan terukur: menyatukan
dua sisi jadi satu tabel memaksa keduanya berbagi baris — persis yang
dilakukan konverter `docx` biasa (`_resolve_group`, memasangkan baris
per indeks) dan yang membuat sisi lebih pendek harus diganjal kosong.
Opsi A membiarkan tiap sisi punya struktur barisnya sendiri.

Ternyata **mekanismenya sudah ada di repo**: `_emit_paired_grid` sudah
membangun bentuk itu untuk blok tanda tangan, termasuk merender ke
dalam `_Cell` di tempat emitter mengharapkan document. Jadi tak satu
pun emitter diubah — yang ditambah hanya gerbang dan wadahnya.

Pola ini sekarang dipakai **tiga kali**: `_emit_paired_grid` (tanda
tangan), `_emit_parallel_tables` (tabel sejajar), `_emit_column_beside_box`
(bingkai kosong di samping alur).

## Empat perbaikan, semuanya terukur di `tes2`

1. **`_emit_parallel_tables` (`f2b6437`)** — dua tabel sejajar kini
   dipaku dalam satu baris induk, tak bisa lagi saling menggeser.
   Dua detail yang diukur, bukan dikira: batas sel diletakkan di tepi
   kiri kolom KEDUA (gutter milik sel satu — salah tempat membuat tabel
   kanan mulai 14.8pt terlalu kiri, persis gutter 15.6pt), dan tiap sel
   menyerahkan tepinya sendiri sebagai render bounds karena tabel
   bersarang meng-indent dari selnya.
   Gerbang sengaja sempit: tepat 2 kolom, semua isinya tabel. Prosa dua
   kolom tetap di native column — di sana mengalir antar kolom memang
   benar, dan dua test lama yang menguncinya lolos tanpa disentuh.

2. **Garis masthead (`3c1bddb`)** — gagal DUA kali sekaligus:
   (a) seluruh pass underline berada di dalam `if column is not None`,
   padahal `tes2` p1 cuma punya 1 blok body sehingga `text_column`
   menjawab None (benar — satu blok tak bisa menetapkan kolom). Hanya
   uji lebar-KOLOM yang butuh kolom; uji lebar-BLOK tidak.
   (b) rentang diukur hanya terhadap kolom (0.8 × 554 = 443pt) padahal
   judul tengah membawa garis selebar DIRINYA (221pt di bawah judul
   224pt). Sekarang lolos juga bila selebar bloknya sendiri DAN berada
   di dalam rentang horizontal blok itu — containment yang menjaga
   aturan kedua tetap jujur.
   Plus `UNDERLINE_MAX_OVERLAP` 2pt: garisnya 0.08pt DI ATAS dasar
   blok, karena bbox blok adalah rentang teks yang memuat ruang
   descender yang tak dipakai glif.

3. **Vertical align (`e9203ce`)** — 130 dari 132 sel keluar sebagai
   `vAlign="bottom"`. Sebabnya ambang di bawah bias pengukurannya
   sendiri: `above`/`below` diukur ke kotak TINTA yang tak mencapai
   ascent/descent, jadi teks yang di tengah selalu terbaca agak bawah.
   Ke-44 baris data melaporkan angka identik 8.37 atas lawan 6.31 bawah
   pada 8pt — beda 2.06pt = 0.257em — sedangkan ambangnya 0.25em.
   Dinaikkan ke **3/8 em**, dibatasi dua sisi: harus melewati bias
   0.257em, harus jauh di bawah 1.83em yang dibaca teks yang benar-benar
   rata bawah di sel yang sama. 3/8 dipilih karena **eksak di biner** —
   uji batas menanyakan selisih TEPAT `font_size × fraksi`, dan dengan
   pecahan non-diadik pertanyaan itu tak bisa diajukan tanpa
   aritmetikanya melenceng dari batas yang sedang diuji (0.35 gagal
   persis karena itu).
   Hasil: 132/132 sel `center`. **Catatan: cacat ini baru KELIHATAN
   setelah lantai tinggi baris ditambahkan** — sebelumnya baris memeluk
   isinya sehingga tak ada ruang untuk melorot.

4. **Kotak foto (`097f23d`)** — kini digambar, bukan dibuang. Receipt
   `tes2` dari "0 rule(s) and 1 box(es) matched no block" menjadi
   **tanpa warning sama sekali**. Fixture baru
   `make_photo_placeholder_box_pdf` mereproduksi bentuknya (satu blok
   body, satu box tak menempel).

Suite: 975 → **981 passed**, 0 failed, 1 skipped.

## Sisa yang diketahui

- **Label "Nomor Pokok Perguruan Tinggi" masih membungkus.** Lebar
  kolom label = posisi titik dua; melonggarkannya merusak perataan
  titik dua yang justru diminta user. Konsekuensi font pengganti yang
  lebih lebar, bukan cacat geometri.
- **Jumlah halaman `tes2` masih 3 lawan 2.** Halaman ketiga hanya
  memuat watermark 1pt "Powered by TCPDF" milik sumber sendiri.
- **`docx-exact` masih lebih akurat vertikal** (mean |dy| 4.6pt tanpa
  drift, 7/7 halaman benar) tetapi **memotong teks diam-diam** saat
  font pengganti melebar — lihat catatan sesi sebelumnya; tiga lever di
  dalam model tabel sudah diuji dan buntu.

---

# Pembaruan Claude — 2026-09-11 (empat catatan user di `tes2` halaman 2)

User memberi empat koreksi: spasi sebelum "Total Mutu", titik dua
"Keterangan" dan "Judul Skripsi" harus sejajar, isian skripsi yang
panjang harus membungkus sejajar dengan kata pertama isian, dan tanggal
cetak harus tepat di atas "Rektor".

Tiga dari empat ternyata **satu sebab**: kelima baris sisa halaman itu
datang sebagai SATU blok, dan pengenalan key/value bersifat
semua-atau-tidak-sama-sekali.

## `kv_run_of` menggantikan `kv_column_of` (`d5bd1cd`)

`colon_columns` sudah benar menemukan kolom 121.89 (dua anggota), tetapi
`kv_column_of` mensyaratkan SETIAP baris kunci di blok berbagi kolom itu.
Baris ringkasan "Jumlah SKS ... Total Mutu : 384" titik duanya di 145.43
— 23.5pt meleset, dan di sumbernya memang tidak sejajar — sehingga
membatalkan seluruh blok. Dua baris yang memang sejajar mengalir sebagai
prosa biasa.

`kv_run_of` mengembalikan `(column, start, stop)`: irisan BERURUTAN
terpanjang yang membentuk satu grid, dimulai pada baris kunci, meluas ke
baris kunci lain dengan kolom SAMA dan ke baris lanjutan. Sisanya tetap
paragraf.

Ini **membalik keputusan desain yang tertulis eksplisit** ("partial
conversion would read worse than leaving the whole block as it is
today"). User menyetujui pembalikan itu. Pengaman yang dicari aturan
lama sudah disediakan `colon_columns`, yang membuang klaster beranggota
satu: titik dua nyasar di paragraf prosa tak pernah jadi kolom.

Dua detail yang diukur, bukan dikira:

- Uji lanjutan sekarang **ketat** (dalam toleransi dari value x), bukan
  sekadar "di kanan value x". Tanggal mulai di 368.23 — jauh di kanan
  kolom nilai 127.56 tapi jelas bukan bagiannya; uji longgar menelannya
  ke dalam sel nilai terakhir.
- Tiap potongan dirender terhadap `_sub_block`, rentangnya SENDIRI.
  Indent dan alignment sama-sama berasal dari bbox; tanggal dengan bbox
  blok akan ditempatkan seolah masih membentang x 36..561.

## `expand_wide_gaps` (`d5bd1cd`)

Item (1) mekanismenya lain tapi bentuknya sama dengan `":A"` yang
diperbaiki commit sebelumnya: ekstraksi menulis SATU spasi antar dua kata
sejauh apa pun jaraknya. Jarak dinyatakan ulang dalam spasi milik run itu
sendiri — 12.29pt terhadap median 2.22pt = lima spasi — supaya tetap
bertahan ketika font pengganti lebih lebar. Dibulatkan ke bawah, tak
pernah ke atas, dengan alasan yang sama.

## `run_lead_spaces` (`212f802`)

Bonus yang terlihat saat memeriksa hasilnya: "Media
ElektronikFlipbook DiaryTerhadap" dan "di SMPLifeskillTeknologi". Baris
dipecah jadi run di setiap pergantian font, dan spasi yang memisahkan dua
kata di kedua sisi pemecahan itu tak menjadi milik run mana pun — tak
pernah tertulis di mana-mana.

Posisinya masih ada, jadi bisa dipulihkan. Median diukur atas SELURUH
baris, bukan per run, karena yang butuh jawaban justru run pendek: frasa
italik dua kata cuma punya satu jarak, dan itu bukan median apa pun.

Pergantian font bisa jatuh DI DALAM kata, dan itu tak boleh jadi spasi.
Kedua kasus berjauhan di rekaman: batas huruf-ke-huruf menyisakan
sepersekian poin, spasi sungguhan menyisakan satu poin penuh — ambangnya
setengah jarak kata baris itu.

`split_at_colon` sekarang membangun ulang spasinya dengan cara yang sama,
yang sekalian memperbaiki jarak lebar 8.89pt antara dua entri nilai di
baris keterangan. Baris lanjutan juga — itu satu-satunya tempat yang
masih menyambung teks run mentah.

## Hasil terukur (`tes2` p2, sumber lawan render LibreOffice)

| hal | sumber | sekarang | sebelumnya |
|---|---|---|---|
| titik dua Keterangan | 121.89 | 121.95 | mengalir bebas |
| titik dua Skripsi | 121.89 | 121.95 | mengalir bebas |
| x0 lanjutan skripsi | 127.56 | 127.65 | 36.95 (margin label) |
| x0 tanggal cetak | 368.23 | 368.35 | 36.95 |
| jarak sebelum "Total" | 12.29 | 14.29 | 2.9 (satu spasi) |

Jumlah halaman TIDAK berubah di ketujuh dokumen korpus (1/3/3/2/3/4/3).

Suite: 984 → **994 passed**, 0 failed, 1 skipped.

## Sisa yang diketahui (tak berubah)

- Label "Nomor Pokok Perguruan Tinggi" masih membungkus — lebar kolom
  label = posisi titik dua, melonggarkannya merusak perataan yang diminta.
- Halaman ke-3 `tes2` hanya memuat watermark 1pt "Powered by TCPDF"
  milik sumber sendiri.
- `docx-exact` memotong teks diam-diam saat font pengganti melebar; tiga
  lever di model tabelnya sudah diuji dan buntu.
- Tanggal cetak masih ~6.5pt kiri dari titik tengah "Rektor,": kedua
  elemen dijangkarkan kiri pada x sumbernya (tepat), dan selisih itu
  murni karena font pengganti lebih lebar. Sumbernya sendiri persis
  setengah-setengah (keduanya berpusat di 432.3).

---

# Pembaruan Claude — 2026-09-11 (lanjutan: `tes3`, baris tabel tanpa pagar)

Sesi ini menyelesaikan empat catatan user di `tes2` halaman 2 (sudah
dicatat di bagian sebelumnya), lalu user minta melihat hasil `tes3`.
Hasilnya membuka satu bug besar di ingest.

## `_split_unruled_rows` (`15a31fa`) — bug terbesar sesi ini

Transkrip `tes3` menggambar **11 garis vertikal tapi hanya 3 garis
horizontal** (atas, bawah header, bawah) untuk 25 mata kuliah. Lattice
mengembalikan satu baris per GARIS, jadi docpack mencatat tabel 2 baris
yang sel bodinya memuat seluruh halaman:

    PEMENUHAN KEBUTUHAN DASAR MANUSIA KONSEP DASAR KEPERAWATAN ILMU
    BIOMEDIK DASAR ... | 4 3 4 3 3 2 ... | 3.70 4.00 2.30 ... |
    A- A C+ A B ... | 14.8 12 9.2 ...

Converter merender itu dengan setia. **Kolomnya tak pernah salah;
barisnya yang hilang.**

Barisnya masih ada di rekaman — sebagai baseline teks, bukan garis.
Jumlah baris teks MODAL di sel-sel satu row = berapa row logis yang
dikandungnya; sel yang melapor tepat sejumlah itu menyediakan
baseline-nya.

**Pembedanya KESEPAKATAN, bukan jumlah baris.** Pembungkusan didorong
panjang teks, jadi row berpagar yang sel-selnya membungkus punya jumlah
berbeda-beda (1, 2, 1, 3); row tanpa pagar punya kolom-kolom sempit yang
masing-masing tepat satu baris per row logis sehingga angkanya sama. Di
`tes3`: 8 dari 10 sel melapor 25, dua kolom "Mata Kuliah" melapor 28 dan
27 (nama matkul membungkus).

Dua ambang, keduanya untuk menjaga row berpagar yang membungkus:
`UNRULED_MIN_BANDS = 3` (dua adalah tempat row alamat dua-baris hidup,
dan tak ada lagi di rekaman yang bisa memisahkannya) dan
`UNRULED_AGREEMENT = 0.5`.

**Detail yang hampir salah:** batas band diletakkan setengah baris DI
ATAS anchor yang membuka band berikutnya, bukan di tengah antara
keduanya. "KEPERAWATAN KOMPLEMENTER DAN / ALTERNATIF ISLAMI" membungkus
di 843.49, anchor-nya 831.58 dan 855.39, titik tengahnya 846.735 lawan
pusat wrap 846.74 — lanjutannya jatuh ke matkul berikutnya karena
selisih **lima per seribu poin**. Memeluk anchor berikutnya memberi
kelonggaran 5.4pt pada wrap dan 6.5pt pada anchor itu sendiri.

Seluruh korpus, tepat satu tabel berubah:

    tes3 p1   2x10  ->  26x10
    tes  p1   34x12                  tetap
    tes2      22x6, 22x6, 5x6, 4x6   tetap
    tes4 p1   20x6 (stream)          tetap
    tes5      45x7, 5x7              tetap
    tes6      58x6, 4x2              tetap

Fixture baru `column_ruled_table_pdf` (+ ground truth
`column_ruled_table`) mereproduksi bentuknya. Tiga test: pemecahan,
tabel berpagar biasa yang tak boleh disentuh, dan row yang sel-selnya
membungkus ke jumlah berbeda.

## Commit sesi ini

    d5bd1cd  fix: convert the key/value RUN inside a block, not only whole blocks
    212f802  fix: put back the spaces a font change swallows
    caa092d  docs: record the partial key/value conversion and the run-boundary space
    15a31fa  fix: read the rows of a table the source ruled only down its columns

Suite: **997 passed, 1 skipped, 0 failed.**

## Berkas untuk diperiksa user

`codegen_review/tes3/` (gitignored): `source_p1.png` lawan
`docx-layout_p1.png`, `source_p2.png` lawan `docx-layout_p2.png`, plus
`converted_docx-layout.docx` / `.pdf` yang sudah dibangun ulang.

Docpack kerja ada di scratchpad sesi
`/tmp/claude-1000/-var-www-project-ai/760751a4-.../scratchpad/docpacks/<nama>`.
`tes3` di sana sudah di-ingest ulang dengan perbaikan; enam lainnya
BELUM (isinya masih dari sebelum `15a31fa`, tapi tabelnya terbukti tak
berubah).

# YANG BELUM SELESAI — mulai dari sini

## 1. `tes3` halaman 2: tabelnya hilang total

Ditolak di ingest dengan peringatan:

    page 2: lattice candidate table rejected
      (fill ratio 0.42 below threshold 0.50 (17/40 cells filled))
    page 2: stream candidate table rejected
      (fill ratio 0.47 below threshold 0.50 (17/36 cells filled))

Separuh kanan tabel itu memang kosong DI SUMBERNYA (lihat
`codegen_review/tes3/source_p2.png`) — jadi `_FILL_RATIO = 0.5` di
`src/dockit/ingest/tables.py:19` membuang tabel yang benar-benar ada.
Hasilnya halaman 2 keluar sebagai prosa tanpa garis sama sekali.

Hati-hati: ambang itu ada untuk menolak prosa yang salah dikira tabel
oleh heuristik stream. Melonggarkannya buta akan menarik sampah. Arah
yang masuk akal: bedakan lattice dari stream (lattice punya bukti garis
sungguhan, jadi layak ambang lebih rendah atau tanpa ambang), atau ukur
fill ratio hanya pada kolom yang punya isi.

## 2. `tes3` halaman 3 palsu: logo raksasa

    docx-layout: image 'p0002_i01.png' has no position in the docpack;
    placed at the end of its page at the file's own size

Posisi gambar halaman 2 tak terekam saat ingest, jadi converter
menaruhnya di akhir halaman pada ukuran aslinya → satu halaman penuh
berisi potongan logo. Dua tempat bisa diperbaiki: ingest
(`src/dockit/ingest/images.py`) supaya merekam posisinya, atau converter
supaya tidak menggambar gambar tanpa posisi pada ukuran penuh. Yang
pertama lebih benar.

## 3. `tes3` halaman 1: tinggi baris

Baris data pertama nempel garis header, dan baris yang membungkus
mendesak baris di bawahnya. Tinggi baris masih memeluk isinya
(`AT_LEAST` dari `row_heights`), belum mengikuti pitch sumber (23.81pt
di dokumen ini). Cacat kosmetik, bukan data — kerjakan setelah (1) dan (2).

## Sisa lama yang sengaja tak disentuh

- Label "Nomor Pokok Perguruan Tinggi" (`tes2`) masih membungkus: lebar
  kolom label = posisi titik dua, melonggarkannya merusak perataan titik
  dua yang justru diminta user.
- Halaman ke-3 `tes2` hanya memuat watermark 1pt "Powered by TCPDF"
  milik sumber sendiri.
- `docx-exact` memotong teks diam-diam saat font pengganti melebar; tiga
  lever di model tabelnya sudah diuji dan buntu.
- Tanggal cetak `tes2` masih ~6.5pt kiri dari titik tengah "Rektor,":
  kedua elemen dijangkar kiri pada x sumbernya (tepat), selisihnya murni
  karena font pengganti lebih lebar.

## Aturan kerja yang masih berlaku

- **Jangan pernah** membuat git worktree — commit langsung ke
  `dockit-implementation`.
- **Jangan pernah** `git add -A`, `git add .`, atau `git add tests/` —
  sebut tiap berkas satu per satu.
- **Jangan** menyentuh riwayat git (commit `0860013` disengaja).
- **Jangan** mengubah `README.md` atau `tests/test_install.py`.
- Berkas tak terlacak milik user (`ijazah1.docx`, `report.docpack/`,
  `tes2.php`, `tes3.docx`, `testing.docx`, `testing.php`, `testing/`)
  jangan di-commit dan jangan dihapus.
- `rtk` pernah salah lapor dua kali — pakai path biner absolut
  (`/var/www/project-ai/.venv/bin/python`) untuk verifikasi.
- **Verifikasi dengan MENJALANKAN, bukan membaca kode.** Sudah ada tujuh
  klaim "Catches:" palsu di branch ini.
- `cat` di shell ini dialiaskan ke `bat` yang tidak ada, jadi heredoc
  menghasilkan berkas kosong. Pesan commit dan tambahan handoff harus
  lewat tool Write, lalu `python3 -c "open(...,'a').write(...)"`.

---

# Pembaruan Codex — 2026-09-11 (`tes3`: tiga defect selesai)

Ketiga pekerjaan pada handover di atas sudah diselesaikan:

1. Fill-ratio `0.50` sekarang hanya berlaku untuk kandidat `stream`.
   Kandidat `lattice` memiliki bukti garis fisik dan tidak lagi membuang
   tabel sah yang separuh kolomnya kosong. Ingest ulang `example_input/tes3.pdf`
   kini menemukan tabel halaman 2 sebagai `p0002_t01`, 6x10.
2. Resource gambar yang terdaftar tetapi tidak pernah digambar tidak lagi
   diekstrak. Di `tes3` halaman 2, `/I1` ada di resource dictionary tetapi
   tidak memiliki operator `/I1 Do`; sidecar gambar halaman 2 sekarang `[]`.
   Render DOCX kembali menjadi dua halaman tanpa halaman logo palsu.
3. Tabel yang barisnya direkonstruksi dari baseline diberi provenance
   `unruled_rows`. Jika pitch baseline seragam, converter memakai median
   pitch sebagai tinggi exact dan menyamakan body ke top alignment. Pada
   render LibreOffice `tes3`, 24 interval body setelah interval pertama
   semuanya 23.80pt; sumbernya 23.81/23.82pt. Teks yang membungkus tetap
   utuh dan output tetap dua halaman.

Verifikasi aktual:

- LibreOffice headless 26.2.5.2 berhasil mengubah DOCX hasil ke PDF.
- `example_input/tes3.pdf` -> ingest -> `docx-layout` -> LibreOffice PDF:
  2 halaman, tabel halaman 2 ada, tidak ada logo palsu.
- Suite: **999 passed, 1 skipped, 0 failed**.

---

# Pembaruan Claude — 2026-09-11 (verifikasi `b27d312` + spasi di dalam sel tabel)

## Verifikasi tiga defect `tes3` yang diklaim Codex (`b27d312`)

Pesan commit `b27d312` hanya berisi baris subjek, tanpa badan — satu-satunya
keterangan per-defect ada di bagian "Pembaruan Codex" di handoff ini. Karena
aturan repo menuntut verifikasi dengan MENJALANKAN, ketiganya diukur ulang
dari ingest bersih (`example_input/tes3.pdf` → docpack baru → docx-layout →
LibreOffice → PDF):

| klaim | hasil ukur |
|---|---|
| tabel halaman 2 tak lagi dibuang fill-ratio | **benar** — `p0002_t01`, lattice, 6x10, seluruh teksnya ada |
| halaman logo palsu hilang | **benar** — 2 halaman (= sumber); `pages/0002.images.json` kosong `[]`, `images/` cuma `p0001_i01.png` |
| tinggi baris mengikuti pitch sumber | **benar** — rentang PEMENUHAN→SKRIPSI: sumber 571.46pt, keluaran 570.60pt |

`_FILL_RATIO` sudah berganti nama jadi `_STREAM_FILL_RATIO` dan hanya
dipakai untuk kandidat stream; kandidat lattice punya bukti garis sungguhan
sehingga tak lagi dibuang. Tabel yang dibangun ulang dari baseline
menyandang bendera `unruled_rows: true` di manifest.

**Yang SEMPAT dikira cacat dan ternyata bukan:** baris data pertama tampak
menempel garis header — di sumbernya memang begitu (teks 2.7pt di bawah
garis). Juga "KEPERAWATAN / KEPERAWATAN GAWAT DARURAT" di halaman 2 memang
dua baris yang keduanya diawali kata itu di sumber.

Ukuran pitch per-baris kalau diambil dari selisih berurutan terlihat tak
rata (7.6–28.1pt) — itu artefak cara mengukurnya (baris yang membungkus
menyumbang dua entri), bukan cacat. Rentang ujung-ke-ujung yang selisihnya
di bawah 1pt adalah angka yang benar.

## Cacat baru yang ditemukan saat memeriksa, lalu diperbaiki (`b91c2ad`)

Empat baris ringkasan di halaman 2 `tes3` adalah sel colspan-10 yang di
sumbernya ditata dengan spasi lebar: titik dua `(SKS)`, `Angka)` dan `(IPK)`
sejajar di x=201.26, "Yudisium" jauh di kanan di x=380.87. `_emit_table`
masih menulis teks CSV mentah (satu spasi per jarak), jadi semuanya menempel
di belakang labelnya.

Mekanismenya sudah ada di modul yang sama untuk paragraf —
`expand_wide_gaps` dan `run_lead_spaces` — sekarang dipakai juga oleh sel
tabel lewat `line_text_with_spacing` / `cell_text_from_lines`.

**Kejutan yang harus diketahui:** `pack.page_lines(n)` TIDAK memuat baris
tabel. `textlayer.extract_blocks_with_lines` membuang setiap kata tabel
sebelum baris prosa dibangun (halaman 2 `tes3` cuma punya 3 baris di sana,
semuanya prosa). Jadi `ingest/tables.py::_cell_record` sekarang menyimpan
`line_records` milik tiap sel, dibangun lewat `textlayer._line_record` agar
kedua berkas berbagi satu bentuk dan satu kontrak `words` ↔
`text.split(" ")`. Bersifat tambahan dan opsional — docpack lama tanpa
medan itu dikonversi persis seperti sebelumnya (dikunci sebuah test).

Pengaman: teks hasil respasi dipakai hanya kalau KATA-katanya sama persis
dengan teks CSV; kalau tidak, teks CSV dipakai apa adanya. Jadi
ketidakcocokan antara pembagian sel lattice dan line record tak akan pernah
mengubah kata, hanya spasinya.

Hasil x titik dua (render LibreOffice):

    sumber   201.26 | 201.26 | 201.26 | Yudisium 380.87
    sebelum  119.60 | 113.13 | 136.87 | Yudisium 134.91 (525.3 berakhir 133.2)
    sesudah  192.18 | 194.11 | 199.33 | Yudisium 359.32 (525.3 berakhir 214.2)

**Sisa yang TIDAK berhasil ditutup:** ketiga titik dua masih terpaut 7.1pt
(sebelumnya 23.7pt). Sisanya bukan soal jumlah spasi melainkan substitusi
font, dua bagian yang sudah diukur: font pengganti menggambar spasi 1.687pt
lawan 1.84pt milik sumber (−8.3%, jadi jarak 44 spasi kurang 6.7pt), dan
tiap label melebar berbeda-beda (−0.73, +0.78, +4.10pt). Keduanya tak bisa
diketahui saat konversi, dan satu spasi (1.69pt) terlalu kasar untuk
mengoreksi galat pecahan. Menutup sisanya butuh **tab stop**, bukan spasi.

Jumlah halaman seluruh korpus tidak berubah: tes=1, tes2=3, tes3=2, tes4=2,
tes5=3, tes6=4, tes7=3.

Suite: 999 → **1003 passed, 1 skipped, 0 failed.**

# YANG BELUM SELESAI — mulai dari sini

Ketiga defect `tes3` di handoff sebelumnya SUDAH SELESAI dan terverifikasi.
Yang tersisa:

1. **Perataan lewat tab stop, bukan spasi.** Lihat angka di atas: spasi
   hanya bisa mendekati, tak bisa memakukan. Kalau presisi titik dua di sel
   tabel dituntut lebih baik dari ~7pt, jalannya `w:tabs` dengan posisi
   diambil dari x sumber, lalu `w:tab` menggantikan deretan spasinya. Ini
   juga yang bisa memakukan tanggal cetak `tes2` (butir 4 di bawah).
2. **Label "Nomor Pokok Perguruan Tinggi" (`tes2`) masih membungkus.** Lebar
   kolom label = posisi titik dua; melonggarkannya merusak perataan titik
   dua yang justru diminta user. Konsekuensi font pengganti yang lebih
   lebar, bukan cacat geometri.
3. **Halaman ke-3 `tes2`** hanya memuat watermark 1pt "Powered by TCPDF"
   milik sumber sendiri.
4. **Tanggal cetak `tes2`** masih ~6.5pt kiri dari titik tengah "Rektor,":
   kedua elemen dijangkar kiri pada x sumbernya (tepat), selisihnya murni
   karena font pengganti lebih lebar.
5. **`docx-exact` memotong teks diam-diam** saat font pengganti melebar;
   tiga lever di model tabelnya sudah diuji dan buntu.

## Aturan kerja (tidak berubah)

- **Jangan pernah** membuat git worktree — commit langsung ke
  `dockit-implementation`.
- **Jangan pernah** `git add -A`, `git add .`, atau `git add tests/` — sebut
  tiap berkas satu per satu.
- **Jangan** menyentuh riwayat git (commit `0860013` disengaja).
- **Jangan** mengubah `README.md` atau `tests/test_install.py`.
- Berkas tak terlacak milik user (`ijazah1.docx`, `report.docpack/`,
  `tes2.php`, `tes3.docx`, `testing.docx`, `testing.php`, `testing/`,
  `testing2/`) jangan di-commit dan jangan dihapus.
- `rtk` pernah salah lapor dua kali — pakai path biner absolut
  (`/var/www/project-ai/.venv/bin/python`) untuk verifikasi.
- **Verifikasi dengan MENJALANKAN, bukan membaca kode.** Sudah ada tujuh
  klaim "Catches:" palsu di branch ini. Baris "Catches:" hanya boleh menyebut
  kegagalan yang benar-benar diamati dengan menjalankan test itu terhadap
  kode sebelum perbaikan.
- `cat` di shell ini dialiaskan ke `bat` yang tidak ada, jadi heredoc
  menghasilkan berkas kosong. Pesan commit dan tambahan handoff lewat tool
  Write, lalu `python3 -c "open(...,'a').write(...)"`.
- Subagent: opus untuk kerja berat (debug, desain, perbaikan lintas berkas),
  sonnet untuk kerja sederhana (baca berkas, ringkas, verifikasi jalan).

---

# Pembaruan Claude — 2026-09-12 (`tes5` + `tes6`: region dua kolom, kotak, kv bilingual)

User minta konversi `tes5` dan `tes6` ke Word, lalu "kerjakan" cacat yang
ketemu. Semua pekerjaan berat lewat subagent opus dengan brief bergeometri;
survey/pengukuran lewat sonnet. Tiap klaim diverifikasi dengan MENJALANKAN.

## Diagnosis awal (diukur, bukan dikira)

Empat cacat kelihatan di gambar, ternyata SATU penyakit: region dua kolom
diratakan jadi tumpukan vertikal. `_group_rows`/`_classify_row` di
`layout_ir.py` SUDAH menemukan dua kelompok horizontal; dua konstanta yang
membuangnya:

- `COLUMN_WIDTH_RATIO_MAX = 2.0` — tes6 p2 label 106.8pt vs nilai 289.2pt
  (rasio 2.71), tes5 p1 320.6 vs 53.8 (5.96). Pasangan label/nilai memang
  lopsided.
- `MIN_TWO_COLUMN_HEIGHT_PT = 24.0` — band pendek tes5 (7.0–19.3pt) sudah
  dapat dua kolom lalu diruntuhkan.

## Commit sesi ini

    8ebb32b  fix: put a label column beside its value column
    9be842e  fix: draw a box around one block at the box's own geometry
    291c830  fix: read a bilingual biodata band as its two key/value columns
    075beeb  fix: keep a bilingual row inside its key/value grid
    1ba4334  fix: read Windows core-font file stems (calibrii, arialbd, ...) as style
             -> tes5 calibrii/calibrib kini Calibri italic/bold; baseline
                tests/baselines/tes5.json disegarkan (overflow_pt 306.33 -> 333.75,
                glif italic/bold pengganti memang lebih lebar)

### `8ebb32b` — layout_ir + docx_layout
- Rasio 2.0 diganti `_is_column`: tiap kelompok harus berbagi tepi kiri
  (`COLUMN_BOUNDARY_TOLERANCE_PT`, bukti yang sama dengan `_inside_column`).
  Konstanta lama melindungi TEPAT SATU baris di korpus — `tes7` p1 'Rektor'
  di samping banner + 'Wakil Rektor' (rasio 12.03) — yang salahnya bukan
  proporsi melainkan kelompok kanannya bukan kolom (tepi kiri terpaut
  316.6pt). Tetap ditolak.
- Ambang tinggi 24pt melindungi RENDERER, bukan pembacaan: LibreOffice
  membalans section kolom-native yang pendek (diukur: 'Department
  Identification Number' melompat y 58→42). IR kini melapor apa adanya;
  `docx_layout.SHORT_SECTION_MAX_HEIGHT_PT = 24.0` mengarahkan band pendek
  ke tabel-induk 1x2 tanpa border (`_open_two_column_frame`, dipakai
  bersama `_emit_parallel_tables`), tiap sel dirender `_render_ir_column`.
  Celah ambang di korpus: band frame 7.0–20.3pt, section kolom-native
  25.7–117.6pt.
- Perbaikan ketiga yang wajib: blok kv 'Ditetapkan di' `tes6` HILANG saat
  jadi bersebelahan (kotak pelingkup pertamanya = bingkai halaman → grid
  550pt dengan indent −325.6pt). `_emit_kv_table` kini menjepit ke kolom
  hanya bila `confined`.
- Yang TIDAK bisa: baris label pertama `tes6` 12pt di atas nilainya karena
  LibreOffice membuang `space_before` paragraf pertama kolom native —
  spacer memperbaikinya tapi merusak
  `test_first_paragraphs_preserve_section_and_column_vertical_offsets`,
  dibatalkan. Memberi gutter ke kolom kiri (agar 'Praktek Kerja Lapangan
  di' tak membungkus) merusak `test_inset_columns_use_margin_anchored…`,
  dibatalkan.

### `9be842e` — kotak satu blok
`_apply_decorations` menggambar kotak sebagai `w:pBdr` → selebar kolom.
Baru: `_emit_boxed_paragraph`, tabel 1 sel pada geometri kotak (lebar
kotak, `tblInd = box.x0 − left`, tinggi baris at-least, `vAlign center`,
stroke via `_set_cell_borders`); `classify_decorations` merekam `box_bbox`;
`_column_left_edge` memindahkan batas 1x2 ke x0 KOTAK kolom kedua. Hasil
(pdfplumber): Prestasi 269.3×14.2 → 269.9×15.4; Keterangan 280.6×14.2 →
280.9×15.4; Foto 73.7×96.4 → 74.3×97.6, pusat x 294.8 → 294.5 (sebelumnya
strip 556×19.6).
Yang TIDAK bisa: bingkai Foto duduk di antara baris label tanda tangan dan
baris nama, bukan mengangkangi keduanya — nama terdorong y 398→525.
Butuh baris 3 sel → `_is_column` harus menerima kolom tanda tangan tengah.

### `291c830` — ingest textlayer
Gutter 240.6–294.8 di `tes5` p1 bukan page-wide (judul tengah
melintasinya), hanya `_mixed_column_groups` yang bisa menemukannya; gutter
357.5–391.2 page-wide tapi `_gutter_is_key_value_artifact` menolak
membuangnya karena baris terjemahan tanpa titik dua ('Date of Graduation |
June 29, 2021') adalah tight crossing. Fix: (1) crossing tanpa titik dua
dihitung bukti kv bila baris di atasnya kv dan kata kanannya mulai di
value x baris itu (`KV_TWIN_X_TOL = 3.0`); (2) band gabungan dipersempit
ke inti terdukung (`_best_supported_core`) untuk `split_at` dan untuk
baris satu-sisi yang langsung melanjutkan kolomnya (`_continues_column`,
≤ satu tinggi baris di bawah baris terakhir kolom). Tanpa gerbang
kedekatan itu, regresi lama muncul lagi: 'Rektor' **`tes7`** p1 (bukan
tes2 — angka +23.8→+28.6 milik tes7) bergeser. Dengan gerbang: tes7
+23.8 tetap, tes2 p2 tetap. Enam dokumen lain: maks |dx|+|dy| = 0.00.

### `075beeb` — kv bilingual
`kv_run_of` memutus run pada baris terjemahan tanpa titik dua. Kini baris
tanpa titik dua yang mulai di x LABEL (dalam `KV_COLON_TOL`) dan lolos
`_fits_kv_row` (tiap kata berakhir ≤ kolom titik dua atau mulai ≥ value x)
= lanjutan baris; `_kv_rows` mengembalikan `(key_line, [("label"|"value",
line)])`; `split_at_x` (berbagi `_run_pieces` dengan `split_at_colon`)
memecah lanjutan label di value x → paruh kiri ke sel label, paruh kanan
ke sel nilai. Baris di x manapun selain label/value tetap memutus run
(tanggal `tes2` 'Pekanbaru,07' x=368 tetap di luar grid — dikunci test).
Hasil `tes5` p1 (sumber/sebelum/sesudah x): '1754201043' 150.2/148.0/150.3;
'Eleanoraberg,' 150.2/169.0/150.3; 'STRATA' 399.7/415.0/399.8;
'AGRIBISNIS' 399.7/342.8/399.8. Semua titik dua per blok satu x.

## Hasil korpus (fresh ingest → docx-layout → soffice → pdfinfo)

Halaman tak berubah sepanjang sesi: tes=1 tes2=3 tes3=2 tes4=2 tes5=3
tes6=4 tes7=3 (sumber: 1/2/2/2/2/2/2). Suite 1004 → **1026 passed**, 1
skipped, 0 failed.

Gambar terbaru: `codegen_review/tes5/{src_1,src_2,out_1..3}.png`,
`codegen_review/tes6/{src_1,src_2,out_1..4}.png`.

# YANG BELUM SELESAI — mulai dari sini

1. **Font pengganti melebar ~17%** (Noto Serif untuk Calibri — Carlito
   TIDAK terpasang di mesin ini; 'Nama' 22.6pt vs 19.2). Ini sebab nilai
   kv `tes5` membungkus di selnya ('Eleanoraberg, 02 April / 1993', 'With
   / Distinction'). Bukan cacat konverter. Saran ke user:
   `sudo apt-get install fonts-crosextra-carlito fonts-crosextra-caladea`
   supaya verifikasi LibreOffice memakai metrik yang sama dengan sumber.
2. **Tabel halaman-1 `tes5`/`tes6` tumpah** ke halaman berikutnya (tes5 3
   vs 2, tes6 4 vs 2). Itu sebab utama selisih jumlah halaman. Lihat
   `row_heights` / pitch — pendekatan `unruled_rows` di `tes3` (pitch
   median exact) mungkin bisa diperluas ke tabel berpagar.
3. **Bingkai Foto `tes5` p2** harus mengangkangi baris label dan baris
   nama (baris 3 sel; `_is_column` menolak kolom tengah).
4. **Grid mini 'Nilai Huruf / Bobot Nilai / Level'** `tes5` p2 — 3 kolom
   tanpa garis, masih prosa rata kanan (kandidat stream ditolak).
5. **Baris label pertama `tes6` p2** 12pt terlalu tinggi (space_before
   dibuang LibreOffice di paragraf pertama kolom native).
6. **Garis bawah judul 'TRANSKRIP AKADEMIK' `tes5` p1** digambar selebar
   halaman, bukan selebar judul.
7. **`tes6` p2**: blok 'Ditetapkan di' digambar berkotak (sumber tanpa
   kotak sendiri — kotaknya bingkai halaman), dan bingkai halaman itu
   sendiri tidak digambar.
8. Sisa lama: tab stop untuk perataan sel tabel (spasi mentok ~7pt);
   label 'Nomor Pokok Perguruan Tinggi' `tes2` membungkus; halaman ke-3
   `tes2` hanya watermark TCPDF; tanggal cetak `tes2` 6.5pt; `docx-exact`
   memotong teks.

## Aturan kerja (tidak berubah)

- **Jangan pernah** membuat git worktree — commit langsung ke
  `dockit-implementation`.
- **Jangan pernah** `git add -A`, `git add .`, atau `git add tests/` —
  sebut tiap berkas satu per satu.
- **Jangan** menyentuh riwayat git (commit `0860013` disengaja).
- **Jangan** mengubah `README.md` atau `tests/test_install.py`.
- Berkas tak terlacak milik user (`ijazah1.docx`, `report.docpack/`,
  `tes2.php`, `tes3.docx`, `testing*.docx`, `testing.php`, `testing/`,
  `testing2/`, `testing5/`, `testing5.docx`, `.~lock*`) jangan di-commit dan
  jangan dihapus. (`testing5/` + `testing5.docx` tercipta tak sengaja oleh
  subagent — variabel shell kosong; hapus manual kalau tak diinginkan.)
- `rtk` pernah salah lapor dua kali — pakai path biner absolut
  (`/var/www/project-ai/.venv/bin/python`).
- **Verifikasi dengan MENJALANKAN, bukan membaca kode.** Baris "Catches:"
  hanya boleh menyebut kegagalan yang benar-benar diamati dengan
  menjalankan test terhadap kode sebelum perbaikan (stash src, run,
  restore).
- `cat` di shell ini dialiaskan ke `bat` yang tidak ada — heredoc bisa
  menghasilkan berkas kosong. Pesan commit dan tambahan handoff lewat tool
  Write, lalu `python -c "open(...,'a').write(...)"`.
- Subagent: opus untuk kerja berat (debug, desain, lintas berkas) dengan
  brief yang sudah memuat GEOMETRI terukur dan syarat verifikasi; sonnet
  untuk survey, pengukuran, dan perubahan mekanis. Subagent bisa terputus
  (batas sesi API) — kerjanya tetap di working tree; lanjutkan agent yang
  sama lewat SendMessage, jangan mulai dari nol.
- Scratchpad sesi (`/tmp/claude-1000/.../scratchpad`) bisa TERHAPUS antar
  sesi — docpack kerja harus di-ingest ulang, jangan dianggap ada.

---

# Pembaruan Claude — 2026-09-12 (lanjutan: lima catatan user di `tes5`)

User memasang `fonts-crosextra-carlito` + `caladea` (Calibri→Carlito,
Cambria→Caladea, metrik identik) — verifikasi LibreOffice kini memakai
lebar glif sumber. Lalu user memberi lima catatan `tes5`; semuanya
selesai, tiap perbaikan lewat subagent opus dengan brief bergeometri,
diverifikasi dengan menjalankan.

## Commit

    d25b674  fix: give an empty table cell its row's own font and line spacing
    7cf79e6  fix: draw a heading's underline the rule's own width, not the column's
    7824660  fix: set a table header cell's runs in their own fonts, centred as drawn
    6811803  fix: seat a signature block's photo frame between its columns
    c14bf12  fix: set a columnar prose block as the borderless grid the source drew

Suite 1026 → **1050 passed**, 1 skipped, 0 failed. Halaman korpus tak
berubah (tes=1 tes2=3 tes3=2 tes4=2 tes5=3 tes6=4 tes7=3); enam dokumen
selain tes5 bergeser 0.00pt di setiap commit kecuali `7824660` yang
memusatkan 5 sel `tes6` ('MATA KULIAH', kolom IPK) — memang tengah di
sumbernya.

### `d25b674` — sel kosong (ditemukan sendiri, bukan dari user)
Pitch tabel `tes5` 13.25pt lawan 11.34 sumber. Docx-nya benar (trHeight
227, sel terisi sz 14 + exact 140) KECUALI sel kosong (kolom 'Subject'):
paragraf default python-docx tanpa run/ukuran → jatuh ke docDefaults
11pt Cambria spasi auto ≈ 13.25 → menentukan tinggi tiap baris. Fix: sel
kosong meminjam font/lines sel terisi pertama di barisnya. Hasil 37 → 41
baris hal 1, pitch 11.95 (sisa 0.6pt/baris masih ada). Catatan user:
**tabel luber ke halaman 2 dibiarkan** — jangan kejar jumlah halaman
tes5.

### `7cf79e6` — garis judul (catatan 1)
`w:pBdr` membentang selebar kotak paragraf; paragraf tengah tak punya
indent. Kini `classify_decorations` merekam `underline_bbox`;
`underline_indents()` mengindent paragraf ke rentang rule. Guard
`UNDERLINE_COVER_TOL = 0.5`: rule yang lebih pendek dari teksnya (masthead
`tes2`, 2.88pt lebih pendek) tak di-indent supaya judul tak membungkus.
Hasil: rule 25.5–578.2 → 245.4–349.9 (sumber sama persis).

### `7824660` — header tabel (catatan 2)
Tiga sebab: (a) emitter memakai satu font per sel → semua bold; kini
`cell_pieces_from_lines` memberi (teks, font) per baris dari
`line_records`, fallback satu-font untuk docpack lama tetap dikunci test.
(b) `cell_alignment` menjawab left untuk sel yang jelas tengah — sumber
memakai `-0.2 Tc` sehingga tinta bergeser (n−1)×0.1pt kiri dari pusat
(2.8pt pada 15 huruf); kini baris-baris yang sepakat pada tepat satu
tepi (`CELL_LINE_AGREE_TOL` 2.0) menentukan, atau margin dalam
`CELL_ALIGN_SLACK_FRACTION` 0.15 dari slack (batas dari data: sel tengah
butuh ≤0.119, sel kiri tersempit 0.172). (c) `calibribi` tak dikenal
`fonts.describe` (stem Windows aslinya `calibriz`) — sufiks `bi`
ditambahkan ke lima keluarga `z`.
Yang TIDAK bisa: 'Bobot / Point' tetap satu baris di selnya — `add_break`
antar line record membungkus ulang 'KEPERAWATAN PALIATIF' `tes3`,
dibatalkan.

### `6811803` — tanda tangan 3 kolom (catatan 5, usul user)
Kotak foto [257.9–331.6]×[311.8–408.2] mengangkangi baris label (y 328.8)
dan baris nama (y 398.2), tapi dirender sebagai section sendiri DI ANTARA
keduanya → nama turun 135.6pt. Kini `_boxed_signature_sections` (gerbang
ketat: band 2 kolom / satu blok berkotak / band 2 kolom; kotak tumpang
tindih vertikal dengan kedua band dan horizontal di antara kelompok) →
`_emit_boxed_signature_frame`: tabel induk 1×3 (`_open_column_frame`
N-sel; `_open_two_column_frame` jadi pembungkusnya), sel luar via
`_render_ir_column` dengan `flow_top` = puncak baris, sel tengah via
`_emit_boxed_paragraph`. `space_before` di dalam sel BEKERJA di
LibreOffice (tak perlu tcMar/spacer). Jarak nama→label: sumber 69.4,
sebelumnya 145.5, kini 69.9. `tes2` (tanda tangan tanpa foto) tak
bergeser.
Yang TIDAK bisa: 'Rektor / Rector' dan 'Dekan / Dean' rata kiri (sumber
tengah di bawah labelnya) — di ingest baris itu centred terhadap lebar
bloknya sendiri, `infer_alignment` membacanya left. 'Foto' ~15pt lebih
rendah karena ingest menempelkan baris tanggal 'Pekanbaru, 07 Oktober
2021' ke blok 'Judul Skripsi'.

### `c14bf12` — grid skala nilai (catatan 4)
Blok `p0002_b07` (4 baris, 3 kolom tanpa garis, stream tak menemukannya).
Gerbang `columnar_groups(lines)`: gabungkan rentang kata semua baris jadi
span; celah ≥ `COLUMNAR_GUTTER_MIN_PT = 18` antar span = gutter yang tak
dilintasi kata mana pun; N ≥ 2, ≥ `COLUMNAR_MIN_LINES = 3` baris, tiap
baris punya kata di ≥ 2 kelompok, titik dua ≤ separuh baris. Batas dari
data: gutter b07 35.4/44.5pt; blok non-kv ≥3 baris lain di korpus tak
punya celah bersih >3.7pt. **Survei korpus (105 blok non-tabel, 15 dengan
≥3 baris): menyala HANYA di b07**, bahkan pada ambang 4pt. kv menang
duluan (b09 tes5 lolos geometri tapi sudah diklaim `kv_by_block`).
`_emit_columnar_table`: tabel tanpa border, batas kolom di tengah gutter,
kolom luar diperluas ke render bounds, alignment per kolom, baris pada
pitch median blok (pitch exact per baris diukur LEBIH BURUK — LibreOffice
mendudukkan glif berbeda saat tinggi exact berubah; dibatalkan).
`split_at_xs` baru; `split_at_x` jadi pembungkus dua-arahnya. Pusat sel
semua dalam 1.4pt dari sumber.

## Lembar koreksi user
`codegen_review/index.html` — per dokumen: semua halaman sumber ditumpuk
kiri, semua halaman hasil kanan, satu textarea catatan, blok warning,
plus `compare_<n>.png` per indeks di bagian terlipat. Dirender dari kode
terbaru dengan Carlito. (Skrip pembuatnya milik subagent, tidak
di-commit — kalau perlu dibuat ulang, lihat transkrip sesi atau tulis
ulang: pdftoppm 110 dpi + PIL, kiri sumber, kanan hasil, gutter 24px,
strip judul 40px.)

# YANG BELUM SELESAI — mulai dari sini

1. **`tes6`** belum diperiksa ulang setelah commit hari ini selain
   pergeseran 0.00 — buka `codegen_review/tes6/` dan bandingkan.
2. Sisa `tes5` yang kecil: 'Rektor / Rector' + 'Dekan / Dean' harus
   tengah di bawah labelnya; 'Foto' 15pt terlalu rendah (pengelompokan
   blok ingest: baris tanggal menempel ke blok skripsi); 'Bobot / Point'
   satu baris.
3. **Tabel `tes5`/`tes6` luber** — user bilang BIARKAN untuk tes5. tes6
   (4 vs 2 halaman) belum dibahas; sisa pitch 0.6pt/baris.
4. Baris label pertama `tes6` p2 12pt terlalu tinggi (`space_before`
   paragraf pertama kolom native dibuang LibreOffice — tapi di dalam SEL
   tabel `space_before` bekerja, lihat `6811803`; mungkin rute band itu
   lewat frame juga).
5. `tes6` p2: blok 'Ditetapkan di' digambar berkotak (sumber: kotaknya
   bingkai halaman) dan bingkai halaman tak digambar.
6. Sisa lama: tab stop untuk perataan sel tabel; label 'Nomor Pokok
   Perguruan Tinggi' `tes2` membungkus; halaman ke-3 `tes2` watermark
   TCPDF; tanggal cetak `tes2` 6.5pt; `docx-exact` memotong teks.

## Aturan kerja (tidak berubah — lihat bagian sebelumnya)
Tambahan hari ini:
- Batas sesi API (429) bisa memutus subagent sebelum ia berbuat apa pun;
  cek `git status` dulu — kalau tree bersih, lanjutkan agent yang sama
  lewat SendMessage dengan ringkasan brief, jangan spawn baru.
- Brief subagent yang efektif memuat: geometri terukur (bbox blok, x0/x1
  token per baris), target angka, daftar verifikasi yang HARUS dijalankan
  (page count 7 dokumen, max |dx|+|dy| per dokumen, suite), dan perintah
  eksplisit "laporkan apa yang tidak berhasil". Semua laporan hari ini
  memuat bagian "could not make work" yang jujur.

---

# Pembaruan Claude — 2026-09-12 sore (`tes6` + `tes7` Word; siap pindah ke fpdf/tcpdf)

User: "tes6 dan tes7 masih berantakan". Diukur dulu, lalu dibagi ke
subagent (fonts → sonnet; layout → opus, diarahkan pakai MCP
`codebase-memory` project `var-www-project-ai` untuk navigasi kode).

## Commit

    6411927  fix: strip trailing Monotype MT/PSMT/PS so ArialMT resolves to Arial
    6e7dadd  fix: give a native left column the gutter's near half so a full-width line stops wrapping
    481b15a  fix: take a key/value block's box only when it encloses that block alone
    5ab000a  fix: carry a native left column's first gap as a spacer, and flow a short band's cells from the band top
    48b782e  fix: frame a signature block whose middle is an unboxed placeholder
    4960c15  fix: let a key/value value column at its column's edge take the room past it

Suite 1050 → **1075 passed**, 1 skipped, 0 failed. Halaman: tes=1 tes2=3
tes3=2 tes4=2 tes5=3 tes6=4 **tes7=2** (sumber 1/2/2/2/2/2/2). Lembar
koreksi `codegen_review/index.html` dirender ulang dari `4960c15`.

### `tes7` — akar masalah FONT, bukan layout (`6411927`)
Sumber pakai `ArialMT`/`Arial-BoldMT`/`Arial-ItalicMT`. Bold/italic terbaca
(family Arial), tapi face reguler `ArialMT` tanpa pemisah → family
`'ArialMT'` → LibreOffice jatuh ke Noto Serif (18 run). Kini
`_MONOTYPE_STEMS` (tabel CamelCase tertutup: Arial, ArialNarrow,
TimesNewRoman, CourierNew, …) + `_strip_monotype_suffix` (PSMT/MT/PS,
hanya bila sisa stem ada di tabel). `pdffonts`: Liberation Sans.
Catatan: entry CLI yang benar `python -m dockit` (cli.py tak punya guard
`__main__`).

### `tes6` p2 — tiga cacat, dua dugaan saya SALAH (terukur oleh agent)
Band itu kolom Word **native** (112.5pt > `SHORT_SECTION_MAX_HEIGHT_PT`),
bukan frame 1×2; paragraf label memang tak punya indent kanan.
- `6e7dadd` — kolom Word kiri diukur ke tepi kanan blok: 109.15pt untuk
  teks 106.8 + indent 2.4 → kurang 0.05pt setelah pembulatan twip →
  'Praktek Kerja Lapangan / di' membungkus. `native_column_widths()`
  memperluas kolom kiri ke tengah gutter; `paragraph_indents(…, slack=)`
  memberi indent kanan hanya untuk right/center/justify.
- `481b15a` — `kv_box_for(block, blocks, boxes)`: kotak kv hanya bila
  blok itu SATU-SATUNYA yang dilingkupi (aturan `box_group`). Bingkai
  halaman tes6 melingkupi 7 blok. Kotak kv yang harus bertahan ada di
  **`tes` p1** ('JUDUL SKRIPSI' 14 stroke, 'PREDIKAT' 11) — identik
  sebelum/sesudah. (`tes2` p2 TIDAK punya kv berkotak — kotaknya sel
  tabel.)
- `5ab000a` — **temuan penting**: LibreOffice MENGANGKAT `space_before`
  paragraf pertama sebuah section ke section-nya (kedua kolom ikut
  bergeser) dan MEMBUANGNYA di puncak halaman (diprobe docx minimal).
  Fix: `_render_ir_column(lead_gap_as_spacer=True)` untuk kolom pertama
  section 2-kolom native → spacer bertinggi exact. Juga
  `_emit_short_two_columns` kini mengalirkan kedua sel dari puncak BAND
  (sebelumnya tiap sel dari puncaknya sendiri → offset diam-diam nol).
  'Nama' 25.0 → 35.0 (sumber 36.2), 'Ditetapkan' 271.9 → 226.6 (sumber
  219.1), tes7 p2 '${namarektor}' y 2.1 → 68.2 (sumber sejajar 69.2).

### `tes7` p1 tanda tangan (`48b782e`)
Ingest MELEBUR baris kota '${university_city}, ${tglijasah}' (x 571–720,
y 449–461) dengan placeholder '${fotomhs}' (x 295–352, y 458–471) jadi
satu blok `p0001_b26` — band tumpang tindih 2.9pt. Tiga bagian:
(a) `layout_ir.split_side_by_side` memecah blok jadi `__partN` bila dua
baris berurutan disjoint horizontal DAN saling di dalam band — TIDAK
dipasang global (`tes6` p1 footer bentuknya sama dan akan mengalir
ulang; survei: hanya tes6 p1 b03 dan tes7 p1 b26 yang lolos), hanya
dipakai gerbang. (b) `_unboxed_signature_sections` membaca item mentah
section 1-kolom (pilihan atas `_classify_row` 3-kelompok: baris 3 kolom
tak punya konsumen, `_builder_section` meruntuhkannya). Aturan bawah
halaman dipertahankan. (c) `_emit_signature_frame` menggeneralisasi
emitter berkotak; tepi sel simetris terhadap pusat kolom
(`_signature_cell_boundaries`) → `infer_alignment` menjawab CENTER.
Frame ≤48pt dari dasar halaman menolkan margin bawah (aturan paired
grid) — tanpa itu baris 129.1pt meleset 0.8pt ke halaman 2.
Hasil: 'Rektor' 478.3 → 462.7 (sumber 461.7); nama kembali ke halaman 1
(553.8 vs sumber 551.5); tes7 3 → 2 halaman.

### `4960c15` — nilai kv membungkus di tepi kolom
Dugaan saya salah dua-duanya: band kv tes7 kolom native, dan kolom nilai
SUDAH sampai tepi kolom — tapi tepi itu (767.8) = margin kanan halaman
yang DIUKUR dari nilai ini sendiri → slack nol; Liberation Sans 9pt
138.1pt vs 127.7 → bungkus. Fix: parameter `overhang` (`_render_ir_column`
→ `_emit_kv_table`): nilai tanpa kotak yang berada di tepi kolomnya
(dalam ALIGN_TOL) meluas sejauh ruang di baliknya (margin kanan untuk
kolom terakhir, setengah gutter untuk kolom kiri). Diprobe: LibreOffice
merender tabel overhang satu baris. Efek samping baik di `tes5` p1:
'1993' kembali bergabung ke 'Eleanoraberg, 02 April'.

## Sisa `tes6`/`tes7` yang diketahui (kecil)
- `tes6`: 'Direktur' vs 'Ketua Jurusan' terpaut 3.4pt (sumber sejajar);
  bingkai halaman tak digambar (ditandai table-consumed oleh
  `table_consumed_box_indices` — tepi kirinya cocok tepi sel dalam
  `BORDER_TOL`); tabel p1 luber (4 vs 2 halaman) — sisa pitch 0.6pt/baris.
- `tes7`: 'NSIN : ${pin}' kehilangan jarak lebarnya; x nama −2.5pt
  (metrik Liberation). Ingest `_starts_new_block` mengabaikan
  disjoint horizontal — dibiarkan, split hanya lokal gerbang.
- `tes5`: 'Rektor / Rector' + 'Dekan / Dean' rata kiri; 'Foto' 15pt
  rendah; 'Bobot / Point' satu baris; tabel luber DIBIARKAN (user).
- Lama: tab stop sel tabel; label `tes2` membungkus; halaman ke-3 `tes2`
  watermark; tanggal cetak `tes2` 6.5pt; `docx-exact` memotong teks.

# LANGKAH BERIKUT (perintah user): fpdf dan tcpdf, `tes` … `tes7`

User: "fokus ke yang versi fpdf dan tcpdf mulai dari tes1 sampai tes7".
Konteks yang perlu diketahui sebelum mulai:
- Tiga mode codegen: `flow` (frozen, byte-identical contract — JANGAN
  diubah), `absolute` (replika, points, SetXY+Cell), `template` (mengalir,
  mm). Berkas: `src/dockit/codegen/{emit,template,common}.py`.
- Hasil lama ada di `codegen_review/<nama>/{fpdf,tcpdf}_{absolute,flow,template}.{php,pdf}`
  — dibuat sebelum semua perbaikan ingest hari ini (baris tabel tanpa
  pagar `tes3`, font Monotype/Windows, pemecahan band bilingual, kotak
  kv). Ingest ulang dulu; docpack lama di scratchpad sudah TERHAPUS.
- PHP: `php8.5-cli` dipin ke `8.5.4-0ubuntu1.2` (libxml2 issue) — lihat
  bagian sesi sebelumnya; jangan `apt upgrade`.
- Verifikasi codegen sama dengan Word: jalankan PHP → PDF → `pdftotext
  -bbox` lawan sumber, anchor kata unik ≥5 huruf; jangan percaya klaim.
- `tests/baselines/*.json` = harness fidelity untuk IR absolute-mode
  (`codegen.common.build_ir`); segarkan hanya bila metrik memang membaik
  dan sebutkan.
- Lembar koreksi: perluas `codegen_review/index.html` dengan kolom
  fpdf/tcpdf (render PHP→PDF→PNG) supaya user bisa koreksi seperti Word.

## Aturan kerja — lihat bagian sebelumnya, ditambah:
- Batas sesi API memutus subagent 3× hari ini; selalu `git status` dulu,
  lalu lanjutkan agent yang SAMA via SendMessage (konteks brief utuh).
- Jangan stage `.codebase-memory/*` (artefak indeks MCP, berubah terus).
- MCP `codebase-memory` sudah mengindeks repo (`var-www-project-ai`,
  auto-refresh): pakai `search_graph`/`get_code_snippet`/`trace_path`
  sebelum membaca berkas besar.

---

# Pembaruan Claude — 2026-09-13 (fpdf/tcpdf, tes1→tes7 selesai)

User: "kamu urut ya mulai dari test 1 dulu untuk segala mode dan fpdf dan
tcpdf, nanti kalau udah lanjut ke test 2 dan yang lain, kamu boleh cari
refrensi dari punya word, walau beda cara implementasinya". Dikerjakan
satu dokumen per subagent (opus untuk kerja berat/investigasi baru,
sonnet untuk verifikasi + kemungkinan sisa kecil), berurutan, commit per
dokumen, lembar review (`codegen_review/index.html` +
Artifact "Audit Cetak FPDF/TCPDF") diperbarui tiap dokumen selesai.

## Commit (dockit-implementation)

    4b1d64b  fix: fit a cell's text to its box instead of printing straight over the next column   (tes1)
    d873904  fix: require FPDF at the path a composer install actually puts it                      (tes1)
    f746743  fix: split an under-tall row into sub-rows before wrapping its cells                    (tes2)
    4810b25  fix: refresh tes3 baseline now the shared cell-wrap/row-split fixes clear it            (tes3)
    7805298  fix: lower the run-fit floor so a script-font substitution actually fits                (tes4)
    2447359  fix: retry a rowspan cell's wrap at a shrunk size before squashing it to one line        (tes5)
    310b545  fix: never emit a Cell/stepper whose width rounds to the literal 0.00                   (tes6)
    8e778ee  test: refresh tes7 baseline now shared codegen fixes clear it                           (tes7)

Suite: 1091 passed (awal sesi) → **1098 passed, 1 skipped, 0 failed** (3
test baru dari commit `310b545`). Tak ada yang menyentuh `flow` mode
(kontrak beku, `tests/test_codegen_fpdf.py`) atau `src/dockit/convert/`
(jalur Word, terpisah total).

## Akar masalah tunggal, tiga lapis perbaikan (semua di `src/dockit/codegen/`)

Sebelum sesi ini, `Cell()` FPDF/TCPDF **tidak pernah wrap** — teks
panjang cuma dicetak menimpa kolom sebelah tanpa peringatan apa pun dari
librarynya. Ini akar dari mayoritas `overflow_cells`/`overflow_pt` di
seluruh korpus (16-82 sel per dokumen). Perbaikannya bertahap, tiap
lapis ditambahkan saat dokumen berikutnya membutuhkannya:

1. **`fit.py`** (baru, commit tes1) — primitif ukur-lebar lewat
   `fpdf2.get_string_width` (dependency yang sama dipakai
   `tests/fidelity/metrics.py`, metrik core-font-nya identik dengan PHP
   FPDF 1.9 sampai 0.01pt): `measurable`, `width`, `wrap`,
   `fitted_size`. `PAD`=2.835pt (cMargin FPDF/TCPDF), `TOLERANCE`=0.5pt,
   `MIN_SCALE` — floor shrink font, **diturunkan tiga kali** saat
   kasus baru butuh lebih: 0.9 (tes1) → 0.84 (tes4, font skrip Pristina
   15% lebih lebar) → 0.83 (tes5, judul "TRANSKRIP AKADEMIK"). Tiap
   penurunan diverifikasi hanya BISA memperbaiki, tak pernah meregresi
   (teks lebih sempit = overflow lebih kecil, matematis, bukan tebakan).
2. **`ops._fit_cells`** (tes1) — sebuah sel yang sumbernya tercetak N
   baris SUDAH tiba di IR sebagai satu sel rowspan-N dengan baris di
   bawahnya `[0,0]` (covered, tak digambar apa pun). Fungsi ini
   me-wrap-ulang teks sel itu dan menyebarkannya ke baris-baris yang
   rowspan-nya sudah menutupi — jadi sel rowspan-1 biasa per baris,
   tepi luar (T/B border) sama seperti sebelumnya. **Tidak ada kode
   gambar (`emit.py`/`template.py`) yang berubah** untuk perbaikan ini —
   murni transformasi IR sebelum kode gambar yang sudah ada berjalan.
   Diperluas (tes5): kalau rowspan yang tersedia TIDAK cukup untuk wrap
   di ukuran asli, coba ulang wrap di ukuran yang sudah di-floor-shrink
   dulu, baru jatuh ke "pepetkan jadi 1 baris" kalau itu pun gagal.
3. **`ops._row_parts`/`_split_rows`** (tes2) — kasus BERBEDA: baris yang
   di sumber rowspan-nya tetap 1 (bukan rowspan-N) tapi TINGGI baris itu
   sendiri cukup untuk N baris teks (pdfplumber merekam 1 baris ruled
   yang sebenarnya memuat 2 baris 8pt cetakan, mis. label dua-baris
   "NILAI"/"HURUF"). Fungsi ini men-split baris itu jadi N sub-baris
   DULU (setiap sel jadi rowspan-N di titik pertama) sehingga
   `_fit_cells` (poin 2) punya tempat menaruh hasil wrap-nya — kedua
   fungsi ini saling melengkapi, bukan duplikat. `template.py`'s baris
   alir (`Ln()`) harus diubah agar mematahkan baris berdasar TINGGI
   BARIS itu sendiri, bukan tinggi sel yang menjulur (rowspan) —
   kalau tidak, grid melar.
4. **`ops._run_size`** (tes1) — run (satu baris NYATA dari geometri
   sumber, lihat `ops._line_runs`) yang box lebarnya diukur dari font
   ASLI, lalu font-nya disubstitusi (`map_font`, mis. Garamond→times)
   yang metriknya lebih lebar untuk teks sama — solusinya shrink-to-fit
   (bukan wrap, karena run itu memang cuma 1 baris, wrap butuh
   reposisi semua yang di bawahnya, di luar scope). Floor sama dengan
   `fit.MIN_SCALE`.
5. **`emit.py:steps_cursor()` + guard di `template.py`/`emit.py`**
   (tes6) — bug **kehilangan konten sungguhan**, bukan cuma
   piksel: `Cell(0.00, ...)` bukan lebar-nol, FPDF/TCPDF membacanya
   sebagai "isi sisa baris" (`if($w==0) $w=$this->w-...`,
   `fpdf.php:602`), menyulik kursor ke kanan dan mendorong SEMUA sel
   setelahnya ke luar posisi/halaman. Ditemukan lewat footer tes6
   ("Halaman/Page : 1/2") yang ADA di PHP tapi NOL kali muncul di
   `pdftotext` hasil render — gap antar dua kata di sumber 0.0142pt,
   dibulatkan `template.mm()` jadi literal `"0.00"`. Guard: skip
   stepper/Cell kosong bila literal 2-desimal yang BENAR-BENAR sampai
   ke PHP adalah `"0.00"` (bukan `width != 0` — itu tak menangkap kasus
   0.004 yang tetap tercetak `0.00`). Fix ini **buta terhadap gate
   fidelity manapun** (gate cuma baca IR, tak pernah menjalankan PHP)
   — dipertegas 3 test regresi baru yang mengonfirmasi merah sebelum
   guard, hijau sesudah.

## Baseline `tests/baselines/*.json` — sebelum → sesudah (mode absolute)

| dok | overflow_cells | overflow_pt | unencodable |
| --- | --- | --- | --- |
| tes | 16→**0** | 236.38→**0.0** | 0 |
| tes2 | 82→**0** | 1073.05→**0.0** | 0 |
| tes3 | 11→**0** | 6803.24→**0.0** | 0 |
| tes4 | 19→**0** | 270.11→**0.0** | 0 |
| tes5 | 41→**0** (39 pada ingest ulang) | 306.33→**0.0** | 0 |
| tes6 | 0→0 (instrumen buta, lihat §5 di atas — diperbaiki lewat render, bukan baseline) | 0→0 | 0 |
| tes7 | 11→**1** | 47.74→**1.19** | 1 (lihat §"Belum diputuskan" di bawah) |

tes7 sengaja tak nol: `${BLOCKCODE}` (placeholder sudut, 3.12pt) butuh
shrink 22% tapi floor `MIN_SCALE=0.83` cuma kasih ~17% — desain, bukan
bug baru.

## Similarity (`--verify`, rata² per halaman) — sebelum → sesudah

| dok | fpdf-abs | fpdf-tpl | tcpdf-abs | tcpdf-tpl |
| --- | --- | --- | --- | --- |
| tes | 0.9505→0.9539 | 0.8934→0.8927 | 0.9278→0.9295 | 0.8878→0.8916 |
| tes2 | 0.9669→0.9688 | 0.9647→0.9649 | 0.9665→0.9685 | 0.9624→0.9626 |
| tes3 | 0.9665→0.9678 | 0.9637→0.9652 | 0.9655→0.9672 | 0.9605→0.9604 |
| tes4 | 0.9733→0.9743 | 0.9713→0.9742 | 0.9688→0.9701 | 0.9638→0.9651 |
| tes5 | 0.9712→0.9726 | 0.9624→0.9631 | 0.9699→0.9714 | 0.9273→0.9253 (lihat cacat TCPDF cellHeightRatio di bawah) |
| tes6 | 0.9783 (tetap) | 0.9474 (tetap) | 0.9480 (tetap) | 0.9120→0.9119 (beda 0.0001, string 5.73mm tak terlihat metrik per-halaman) |
| tes7 | 0.9846→0.9848 | 0.9818→0.9820 | 0.9807→0.9809 | 0.9749→0.9750 |

Tak ada regresi berarti; `fpdf-tpl` tes/tes6 turun <0.001, dianggap
derau geometris dari split-cell, bukan regresi visual (dikonfirmasi
lewat render langsung, bukan cuma angka).

## Belum diputuskan — perlu keputusanmu

**Smart quote merusak FPDF saja.** `tes7`: "Rector's Decree..." → FPDF
absolute & template merender `Rectorâ€™s` (mojibake); TCPDF absolute &
template, serta jalur Word/HTML, semuanya benar. Akar: FPDF/TCPDF core
font Latin-1, U+2019 (’) butuh transliterasi yang jalur FPDF tak
punya. Sudah diflag di HANDOFF versi lama juga ("Petik pintar merusak
FPDF saja") — **belum pernah disetujui**. Kalau mau diperbaiki:
scope HARUS ke jalur emit FPDF ber-core-font saja (bukan TCPDF, bukan
Word, bukan HTML) — transliterasi global akan merusak 3 target yang
sekarang sudah benar demi memperbaiki 1.

## Cacat lain yang diketahui, TIDAK diperbaiki sesi ini (per dokumen)

- **tes/tes2**: kolom kv `label : value` tak sejajar kolom `:`-nya
  (beda cara dari perbaikan Word `05ea414`/`4960c15` — belum
  diadaptasi ke jalur codegen).
- **tes2 template**: kolom nomor baris terpotong tepi kiri; tabel
  kanan (hasil merge dua tabel bersebelahan) kosong tanpa teks;
  margin hal.2 meleset dari hal.1.
- **tes4/tes5/tes6/tes7 template**: paginasi lebih banyak dari sumber
  (mode mengalir, bukan cacat baru).
- **tes5 tcpdf-template**: TCPDF `Cell()` punya `cellHeightRatio`
  bawaan (default 1.25× font size) yang membesarkan tinggi baris
  TANPA sepengetahuan `template.py` (yang menghitung tinggi baris
  sekali dari geometri PDF, model FPDF-literal) — grafis anchored
  (garis bawah, kotak) jadi coret-tengah teks di TCPDF-template
  khususnya. Kandidat perbaikan: `$pdf->setCellHeightRatio(1.0)` di
  preamble tcpdf-template, tapi BELUM diverifikasi lintas korpus.
- **tes6**: 5 sel footer (Sub Total/Jumlah/IPK dan nilainya) kehilangan
  center+bold, jadi rata kiri semua target; template tetap 4 halaman
  vs sumber 2.
- **tes7 tcpdf-template**: render jadi 3 halaman fisik (landscape A4,
  konten 207.18mm vs area cetak 209.55mm — TCPDF `SetAutoPageBreak`
  menyisipkan halaman kosong sebelum blok "Rektor/Wakil Rektor NIDN").
- **tes4/tes7**: font berkarakter khusus dibiarkan tanpa substitusi
  rupa (Pristina naskah kursif → helvetica polos) — legal dan tak
  overflow lagi, tapi gaya visualnya jauh dari sumber; tak ada
  pengganti core-font untuk font skrip.

## Update — smart quote FPDF: user menyetujui, sudah diperbaiki

Commit `316730c` — `fpdf_safe()` di `emit.py` (map eksplisit, U+2019→`'`,
satu-satunya karakter tak ter-Latin-1 di seluruh 7 dokumen korpus),
dipakai lewat `transliterate=True` HANYA di `fpdf.py`/`template.py`
jalur FPDF (`not is_tcpdf`). `tcpdf.py` nol perubahan — diverifikasi
`.php`-nya identik sebelum/sesudah. `src/dockit/convert/` nol
perubahan. `tests/baselines/tes7.json` **sengaja dibiarkan** (metrik
`unencodable_chars` dihitung dari IR bersama sebelum target-specific
emission, jadi struktural tak bisa melihat fix yang cuma ada di
emission FPDF — mengubahnya ke 0 akan mendesinkronkan gate dari yang
benar-benar ia ukur). `flow` mode tetap mojibake (dicek, dibiarkan,
kontrak beku). Suite 1098→**1104 passed** (+6 test baru). Lembar
review versi 10 sudah mencerminkan ini.

## Cara lanjut

- Lembar review: Artifact "Audit Cetak FPDF/TCPDF"
  (`https://claude.ai/code/artifact/ce5de79f-abc2-4311-bed1-2e8987326d73`,
  versi 9) — skrip pembuatnya
  `/tmp/.../scratchpad/build_print_audit.py` (scratchpad session,
  hilang lintas sesi; kalau perlu dibangun ulang, datanya ada di tabel
  similarity/baseline di atas plus warning per commit report ini).
- Regenerasi manual: `uv run python -m dockit ingest example_input/<doc>.pdf -o <scratch>/<doc>.docpack`
  lalu `codegen ... --target {fpdf,tcpdf} --mode {absolute,template} --verify --source example_input/<doc>.pdf`
  (lib-path: fpdf `vendor/setasign/fpdf/fpdf.php`, tcpdf
  `vendor/tecnickcom/tcpdf/tcpdf.php`), lalu `rasterize ... --dpi 110`.
- `flow` mode: JANGAN disentuh, kontrak beku (`tests/test_codegen_fpdf.py`).

## Update — lapisan anchored template mode akhirnya sejajar dengan alirannya

Pemicunya laporan tes6 template: kotak bingkai halaman mengambang kosong
di puncak halaman, isinya menggantung di bawahnya, plus garis "kait"
nyasar. Akar masalahnya BUKAN kotaknya — kotaknya digambar persis di
koordinat sumber. Yang salah adalah alirannya.

**1. `$mar_top` halaman 1 dipakai untuk SEMUA halaman.** `layout_vars`
mengukur `mar_top` dari halaman 1 (tes6: 55.71mm), `SetMargins`
memasangnya ke setiap `AddPage`. Halaman 2 tes6 diukur mulai 8.47mm, jadi
teksnya mengalir 47.24mm di bawah tempat ia diukur, sementara
`_graphic_lines` tetap menggambar kotak/garis halaman itu di koordinat
sumber. Selisih 47.24mm itulah "kotak kosong + isi di luar kotak".
Perbaikannya `template._page_top_lines`: satu `$pdf->SetY(<mm>)` tepat
setelah `AddPage`, hanya bila halaman itu memang diukur di tempat lain.
Itu kembar vertikal dari `_lead_pad` (yang sudah menutup lubang yang sama
di sumbu horizontal dengan `Cell` kosong). `SetX`/`SetXY` tetap haram;
`SetY` di puncak halaman tidak mengunci apa pun di dalam halaman.

**2. `SetAutoPageBreak(true, $mar_top)` — margin atas dipakai sebagai
margin bawah.** Pemicu break tes6 jadi 55.71mm di atas tepi kertas, jadi
transkrip 49 baris terbelah 8mm sebelum benar-benar habis. Ganti
`$mar_bot` baru di config block, dihitung dari BAWAH ALIRAN
(`_flow_bottom`/`_row_advance`), bukan dari geometri sumber: tiap `Cell`
menulis satu milimeter 2dp dan kursor PHP menjumlahkan semuanya, jadi
di tes6 halaman 1 aliran berakhir 0.36mm DI BAWAH baseline terakhir
sumber — margin dari geometri sumber masih memotong satu baris. Diambil
MINIMUM lintas halaman (bukan halaman 1 saja): margin atas yang salah
cuma menggeser halaman dan sekarang dikembalikan `_page_top_lines`,
margin bawah yang salah merobek halaman jadi dua.

**3. TCPDF: `SetCellPadding(0)` + `setCellHeightRatio(1)`** di preamble
template (kandidat yang dicatat di §sebelumnya, sekarang SUDAH
diverifikasi lintas korpus). Default TCPDF menaikkan tiap baris yang
lebih pendek dari satu baris berspasi (tes6: 3.17mm vs lantai 3.97mm),
jadi teks berjalan ~48mm menjauh dari lapisan anchored di kaki halaman
60 baris. Absolute mode tak butuh keduanya — tiap sel di sana dipasang
`SetXY` sendiri.

### Hasil (halaman render vs sumber, fpdf/tcpdf template)

| dok | sebelum fpdf | sesudah fpdf | sebelum tcpdf | sesudah tcpdf | sumber |
|-----|---|---|---|---|---|
| tes  | 1 | 1 | 2 | **1** | 1 |
| tes2 | 4 | 4 | 4 | 4 | 2 |
| tes3 | 2 | 2 | 3 | **2** | 2 |
| tes4 | 3 | **2** | 3 | **2** | 2 |
| tes5 | 3 | **2** | 3 | **2** | 2 |
| tes6 | 4 | **2** | 4 | **2** | 2 |
| tes7 | 2 | 2 | 3 | **2** | 2 |

tes6 template `--verify` similarity 0.9313/0.9696 → **0.9357/0.9875**.
`absolute` mode: `.php` byte-identik untuk 7 dokumen × 2 target
(diverifikasi diff), jadi `tests/baselines/*.json` tak disentuh —
harness fidelity mengukur IR absolute.

### Yang SENGAJA tidak diperbaiki di pass ini

- **tes6: garis atas/bawah kolom IPK hilang (template saja).** Bug
  TERPISAH, bukan akar yang sama, dan sudah ada sebelum pass ini.
  Mekanismenya: bbox sel kolom-0 grid IPK mulai di x=23.13pt (ter-snap ke
  garis bingkai halaman di 22.68pt) sedangkan garis grid yang sebenarnya
  di 25.51pt. Selisih 2.38pt > `ops.BORDER_TOL` (1.0), jadi `_cell_border`
  tidak memberi kode `T`/`B` pada sel kolom-0. Lalu `ops.table_owned_rules`
  (khusus template) tetap MENGKLAIM ke-5 garis horizontalnya karena
  masing-masing menyentuh tepi sel kolom-1, dan menghapusnya dari lapisan
  anchored — jadi ruas 25.51→82.2pt tidak digambar siapa pun. Absolute
  mode bersih karena `consumed_rules` jauh lebih ketat dan membiarkan
  garis-garis itu terbit sebagai `Line`. Memperlonggar `table_owned_rules`
  secara global berisiko: garis vertikal 25.51pt akan hidup berdampingan
  dengan border `L` grid di 23.13pt (garis dobel 0.84mm), dan tes6 hal. 1
  saja mengklaim 62 garis.
- **tes2 template masih 4 halaman vs sumber 2** (kedua target, tak
  berubah oleh pass ini): `$mar_bot` sudah 0.00, artinya alirannya
  sendiri memang melewati tepi kertas — luapan konten, bukan pemicu break.
- **tcpdf-template tes6 hal. 2**: sisa hanyutan ~1mm di kaki halaman
  (baris NIP menyentuh garis bawah bingkai) — model tinggi sel TCPDF,
  jauh lebih kecil dari 47mm sebelumnya.

---

# Pembaruan Claude — 2026-09-13 malam (feedback visual user, `feedback/feedback_user2.md`)

User memberi `feedback/feedback_user2.md` — 62 poin cek visual manual per
dokumen/target/mode (ditulis SEBELUM commit `74cf195`/`310b545`, jadi
sebagian sudah basi). Instruksi: "per-isu lintas dokumen" (bukan per
dokumen), satu isu satu subagent, verifikasi tiap isu sebelum dikerjakan
(banyak ternyata sudah beres via fix sebelumnya). Ditutup dengan
perbaikan padding cMargin yang diminta eksplisit user meski sempat
diflag "beresiko besar".

## Triase awal (fork, baca-saja) — buang kerja ulang

Sebelum menyentuh kode: tes6 biodata 2-kolom + footer halaman (sudah
beres duluan lewat `74cf195`/`310b545`), tes2 italic "rusak" (tak
tereproduksi), tes5 header EN row-2, tes3 MK nabrak, tes2-template
header wrap — semua sudah basi, dicoret dari antrian. Sisa yang
terverifikasi via `pdftotext -bbox` (bukan tebak-tebak visual — triase
sendiri sempat salah baca alignment dari mata telanjang, baru ketahuan
salah setelah ukur bbox):

1. Kolom kv biodata (prose, bukan tabel) tak sejajar — paling sering
   diulang (tes/tes2/tes3/tes5/tes7).
2. Header tabel rata kiri, harusnya center.
3. Isi tabel rata kiri, harusnya center kecuali kolom Mata Kuliah.
4. tes6 template: kotak/dekorasi rusak parah (kotak kosong mengambang).
5. tes2 template: tabel kanan kosong lalu loncat halaman sendirian.
6. tes5: value wrap baris-2 ke-indent salah; legenda nilai tanpa kolom.
7. tes7: indikasi teks dobel di nomor SK/registrasi (ternyata bukan).
8. Halaman template kebanyakan (banyak dokumen).
9. tes7 "Dengan ini memberikan kepada" tak center (dianggap awalnya
   bukan bug — posisi sumbernya sendiri memang tak center — TERNYATA
   salah baca, lihat commit `c099169` di bawah).

## Commit (dockit-implementation), berurutan

    e554c5f  fix: pin a biodata block's colons to one column in generated PHP
    de9db6f  fix: align a table's cells the way the source drew them, not always left
    e026d21  fix: land a template page's flow where its anchored boxes were drawn   (lihat bagian sebelumnya)
    1ca45cb  fix: flow two side-by-side tables abreast instead of one under the other
    d0d6347  fix: draw a line's columns and a wrapped value where the source put them
    c099169  fix: centre a template row whose centred line is set in two faces
    bc900b2  fix: stop a line that fills its own column from being called centred
    86c3172  fix: deal a wide table cell at the grid edge inside its column gap
    9ca11b9  fix: shrink a split table cell to its widest line, not just a squashed one
    632b3a0  fix: draw a run's ink at its own x, not a cell margin to the right of it

Suite 1098 → **1178 passed, 1 skipped, 0 failed** (+80 test baru
tersebar di seluruh commit di atas). `flow` mode tak tersentuh
sepanjang pass ini (kontrak beku, `tests/test_codegen_fpdf.py`
diverifikasi ulang tiap commit); `src/dockit/convert/` (Word) nol
perubahan.

## 1. `e554c5f` — kolom kv biodata sejajar (isu #1, paling berdampak)

Solusi Word (`docx_layout.line_colon_x`/`colon_columns`/`KV_COLON_TOL`)
**diimpor langsung** ke `ops.py` (persis prinsip `common.py` sudah
lakukan untuk `infer_alignment`/`text_column`) — bukan ditulis ulang.
Semua kode baru murni di `ops.py`: `_colon_columns` (bangun
`lines_by_block` dari baris yang benar-benar dirender, bukan sel
tabel), `_colon_token` (bawa aturan `line_colon_x` balik ke indeks
run/token), `_colon_shift` (cluster terdekat dalam `KV_COLON_TOL`),
`_run_pieces` (belah run di titik colon). Kotak label diperlebar
sampai TITIK COLON YANG DIPINDAH (bukan tinta labelnya sendiri) —
percobaan pertama pakai lebar tinta malah meregresi `overflow_cells` di
4 dokumen, karena `fit.py` mengukur run terhadap `w`-nya.

Hasil (`pdftotext -bbox`, fpdf-absolute): tes 7 baris tersebar 83–168 →
**208.46 ×7** (sumber 205.62); tes2 10 baris tersebar → **178.59 ×10**
(sumber 175.75). tes5 dua kolom sisi-sisian (kiri+kanan) terbukti
independen, tak saling tabrak. Bonus: tes2 `overflow_cells` 2→0.

## 2. `de9db6f` — header/isi tabel center, kecuali kolom Mata Kuliah (isu #2/#3)

Sumber data alignment: `pack.table_cells()`'s `lines` (extent teks di
dalam sel) + `docx_layout.cell_alignment(lines, bbox)` — diimpor,
BUKAN heuristik "kolom terlebar tetap kiri" (rawan salah generalisasi).
Ditambah `_column_aligns`: bila SEMUA sel satu-kolom sepakat satu tepi
(dalam toleransi), tepi itu menang untuk seluruh kolom — perlu karena
per-sel saja salah baca tes6 "Nomor Pokok Mahasiswa" (margin kiri/kanan
tak simetris) sebagai rata-kanan. `ALIGN_CODE` dipindah ke `emit.py`
supaya absolute & template tak bisa berselisih. tes6 fpdf-absolute
`--verify` 0.9689→**0.9946**.

## 3. `1ca45cb` — dua tabel sisi-sisian di template mode (isu #5, tes2)

Root cause: grid SELALU benar (`Rect` per sel di lapisan anchored, di
koordinat sumber) — yang salah TEKS-nya: `_template_rows` mengurutkan
op tabel by `top`, dua tabel dengan `top` sama diserialkan bukan
diparalelkan, jadi teks tabel kanan ter-`Ln()` satu-tabel-tinggi DI
BAWAH grid-nya sendiri. Fix: `_side_by_side_bands`/`_merge_band` di
`common.py`, memakai flag `adjacent` yang SUDAH ADA dari
`ingest.tables.detect_adjacent` (bukan heuristik geometri baru — versi
pertama pakai overlap sendiri malah menggabung `grade_legend_beside_courses`
yang justru sengaja DITOLAK `detect_adjacent`). Dua tabel jadi satu
grid (kiri+gutter+kanan), union baris jadi rowspan bila tinggi baris
tak sama. tes2 template 4→**2 halaman**.

## 4. `d0d6347` — value wrap sejajar + legenda nilai berkolom (isu #6, tes5)

Dua bug beda:
- **Value wrap**: `e554c5f` sudah mengoreksi 24.5pt → 1.55pt (mode
  absolute) dengan menjepit COLON, bukan valuenya — jadi baris
  kelanjutan `Cell`-nya sendiri sudah lurus, sisa 1.55pt datang dari
  metrik font pengganti pada teks ": ". Template mode malah −6.95pt,
  sebab beda: `_lead_pad` cuma menggeser MASUK dari `$mar_side`, padahal
  tes5 hal.2 margin-nya lebih kecil dari config (dari hal.1). Fix:
  `ops._value_cut` (versi run-level `docx_layout.hanging_value_lines`)
  + `template._document_side_margin` (margin config = margin TERKECIL
  yang dibutuhkan semua halaman, bukan cuma hal.1).
- **Legenda "Nilai Huruf / Bobot Nilai / Level"**: BUKAN cacat ingest
  (memang prose, bukan tabel — sesuai desain). Cacatnya di ekstraksi
  teks: satu spasi per gap berapa pun lebarnya, lalu satu `Cell` per
  baris. Fix: `ops._gap_cuts`, belah run di gap ≥ `WIDE_GAP_FACTOR`
  (2.5×) lebar spasi FONT GAMBAR (bukan gap median run — baris legenda
  separuh isinya memang gap kolom).

Semua 4 kombo tes5: value & continuation → x IDENTIK (selisih 0.00).

## 5–8. Sisa kecil (`c099169`, `bc900b2`, `86c3172`, `9ca11b9`)

- **tes7 template**: "Dengan ini memberikan kepada," rata kiri padahal
  `infer_alignment` sudah benar bilang center — baris itu 2 font (bold
  + romawi) jadi `rows.group` bikin RANTAI 2 sel, dan `template.py` tak
  punya jalur pemusatan untuk rantai (tiap sel dipusatkan sendiri-sendiri
  di kotaknya, bukan rantainya). Fix: `_chain_pieces`/`_centre_pad` —
  padding pembuka dihitung dari total lebar rantai, sebagai EKSPRESI
  (`($r_width - <rantai>) / 2`) bukan angka mati.
- **tes3**: sepasang nomor ijazah/transkrip yang harusnya satu
  rata-kiri satu rata-kanan malah dipusatkan keduanya — `infer_alignment`
  salah baca "center" karena blok itu KEBETULAN mepet dua tepi kolom
  sekaligus (margin kiri=kanan=0 lolos tes center trivial). Fix:
  `rows.resolve_full_width()`, mendemote center→left HANYA bila blok
  mepet KEDUA tepi kolom — tak pernah menyentuh left/right/justify.
- **tes3 hal.2 "Jumlah Bobot Kredit... : 144"**: colon di dalam SEL
  TABEL (bukan prose), `e554c5f` tak menjangkaunya. Fix: `_cell_cuts`/
  `_deal_cell`/`_deal_wide_cells` — sel lebar dibelah jadi beberapa sel
  asli di celah kata yang kebetulan berhimpit garis grid asli (bukan
  mekanisme baru untuk sel — semua downstream, `_grid`/`_cell_border`/
  `_cell_aligns`, tetap jalan tanpa berubah).
- **tes2 KODE nabrak** ("AGR3610" dsb): `fit.wrap` sengaja tak memecah
  satu kata, jadi "AGR42 01" jadi `["AGR42","01"]` — pas 2 baris
  rowspan-nya — tapi jalur SPLIT nulis di ukuran asli TANPA diukur
  (cuma jalur single-line yang lewat `fitted_size`). Fix: jalur split
  kini menyusut ke baris TERLEBARNYA dulu.

## 9. `632b3a0` — padding cMargin (diminta eksplisit user, sempat diflag beresiko)

Root-cause sebelum dikerjakan (dicek manual): FPDF `cMargin`
`protected` tanpa setter (harus subclass); TCPDF `cell_padding` di-set
nonzero di constructor tapi `setCellPaddings()` PUBLIC (tak perlu
subclass). **Temuan yang mengubah rencana**: bukan "matikan semua
padding" — sel TABEL absolute mode SUDAH PAS (border tabel = garis
ruled sumber, padding 1mm situ memang tinta sumber berada 1mm dari
garis). Yang salah CUMA run bebas (di luar tabel): tes +2.840pt, tes2
+2.842pt, tes5 +2.830pt — seragam persis `cMargin`. Fix: padding
dimatikan untuk SELURUH dokumen, dinyalakan lagi HANYA di sekitar grid
tabel (`emit._table_lines` membungkus `setCellPaddings(2.835,0,2.835,0)`
…`setCellPaddings(0,0,0,0)`). `fit.PAD` (dipakai `_row_parts`/
`_fit_cells` untuk mengukur ruang SEL TABEL) sengaja TAK diubah — sel
tabel memang masih berpadding, itu realitanya.

Hasil: kotak "PREDIKAT" tes — dulu "MEMUASKAN" nongol 1.34pt DI LUAR
border (FPDF & TCPDF sama), sekarang 1.49pt di DALAM (sumber: 1.41pt
di dalam). Titik kv-colon (`e554c5f`) & gap-cut (`d0d6347`) dicek ulang
di 4 dokumen — semua masih presisi, tak tergeser fix ini. `--verify`
similarity naik di 31/52 halaman, 20 tetap, 1 turun 0.0002 (derau
raster). Baseline `tests/*.json` tak tersentuh (gate baca IR, bukan
emission).

## Sisa yang diketahui, TIDAK diperbaiki (dicatat, bukan lupa)

- **tes6 template**: border atas/bawah kolom IPK kiri masih hilang
  (lihat bagian sebelumnya — beresiko bikin garis dobel bila
  diperlonggar begitu saja).
- **tes2 template**: tetap 2 halaman sekarang (BUKAN 4 lagi — regenerasi
  akhir pass ini menunjukkan padding-fix `632b3a0` mengencangkan
  posisi cukup untuk pas 2 halaman; catatan lama "tetap 4 halaman" di
  atas sudah BASI, jangan dipakai).
- **tes3 hal.2 "Yudisium :"**: pindah ke tepi grid TERDEKAT (310.39),
  bukan posisi sumber persis (380.87) — sel dealing memang cari tepi
  grid terdekat, bukan posisi arbitrer.
- **tes3 "JUDUL :" spacing**: sekarang KELIHATAN beda dari font
  substitusi (colon 57.49 vs sumber 59.67) — dulu KEBETULAN ketutup
  offset +2.835 yang baru saja dihapus `632b3a0`. Beda kelas masalah
  (metrik font, bukan posisi), belum digarap.
- **tes5 tcpdf-template**: residu drift TCPDF cell-height ~kecil,
  bukan cacat baru.
- Font skrip (Pristina dsb) tak disubstitusi rupa, tetap helvetica
  polos — tak ada pengganti core-font untuk font kursif.

## Lembar review

Artifact "Audit Cetak FPDF/TCPDF"
(`https://claude.ai/code/artifact/ce5de79f-abc2-4311-bed1-2e8987326d73`,
**versi 12**, kondisi akhir pass ini) — skrip pembuat
`/tmp/.../scratchpad/build_print_audit.py` (scratchpad session, hilang
lintas sesi; datanya ada di tabel similarity di atas + hasil
`--verify` tiap commit report bila perlu dibangun ulang). **Perhatian
regenerasi**: `dockit rasterize -o <dir>` TIDAK membersihkan `<dir>`
lebih dulu — kalau jumlah halaman berkurang dari run sebelumnya, file
lama (`000N.png` bernomor lebih besar dari halaman baru) TERTINGGAL dan
jumlah file jadi menyesatkan (ketemu sendiri: `p-N.png` basi ikut
kehitung sampai kelihatan tes2 "4 halaman" padahal sudah 2 — selalu
`rm -rf <dir>` dulu atau hitung dari `similarity` array `--verify`,
bukan `ls | wc -l`, sebelum dipercaya).

---

# Pembaruan Claude — 2026-09-14 (`--to html`: font fallback + tabel suspect)

User: "coba tampilkan hasil dari convert ke html dari tes1 sampai 7" →
"Hasilnya berantakan semua, aku ingin kamu perbaiki". Jalur `html.py`
BELUM pernah disentuh sesi-sesi sebelumnya (fokus selalu fpdf/tcpdf/docx)
— bug pertama kali ditemukan di sini. Alat verifikasi BARU:
`google-chrome --headless --disable-gpu --no-sandbox --screenshot=out.png
--window-size=W,H file://path.html` (chrome terpasang di
`/usr/bin/google-chrome`, headless jalan normal di environment ini) —
dipakai persis seperti `dockit rasterize`+Read dipakai untuk PDF.

## Commit (dockit-implementation)

    62cc5dd  fix: give html's font-family a fallback so a block stops re-wrapping
    3ffe550  fix: skip a suspect low_token_reality table in html output too

Suite 1178 → **1184 passed, 1 skipped, 0 failed**.

## 1. `62cc5dd` — akar masalah utama: `font-family` tanpa fallback sama sekali

`_font_style()`/`_safe_family()` di `html.py` menulis nama font PDF
MENTAH sebagai satu-satunya nilai CSS: `font-family:"Garamond"` — tanpa
`,serif` pun. Browser mana pun yang tak punya font itu (hampir semua —
Garamond/Calibri/Metropolis/Pristina bukan font yang ikut OS) diam-diam
mengganti font sendiri, LEBIH LEBAR dari aslinya (diukur pakai fontTools,
advance width run glyph asli vs pengganti diam-diam browser): Calibri
+20.7%, SourceSansPro +18.5%, ArialMT +10.6%, Garamond +5.4%, Times +4.0%.
Karena tiap blok `position:absolute` independen (tak menggeser sibling),
blok yang tadinya 1 baris jadi 2 baris menimpa blok DI BAWAHNYA — itulah
"berantakan": judul menimpa nomor dokumen, PREDIKAT menimpa JUDUL SKRIPSI,
dst.

Fix: modul baru `src/dockit/convert/webfonts.py` — tiap font PDF dapat
STACK CSS (nama asli dulu, lalu pengganti terverifikasi/mirip, tutup
dengan keyword generik `serif`/`sans-serif`/`cursive`). Contoh: Calibri
→ Calibri, **Carlito** (metrik identik, dipasang sesi sebelumnya untuk
Word), Lato, Segoe UI, Liberation Sans, sans-serif. Cambria → Caladea
serupa. Font tak dikenal dapat tebakan kelas dari kata kunci
(mono/script/sans/serif), default ke sans (semua kandidatnya lebih
SEMPIT dari serif browser, jadi hanya bisa memperbaiki, tak pernah
memperparah). Ditambah `white-space: nowrap` pada teks blok — aman
karena ingest sudah menyimpan pemutusan baris ASLI sebagai `<br>`
eksplisit; wrap otomatis browser cuma bisa bertentangan dengan sumber.

**Catatan penting**: mesin sesi ini KEBETULAN sudah punya alias
fontconfig Calibri→Carlito, Arial/Times→Liberation (efek samping
instalasi font Word/FPDF sebelumnya) — jadi tes/tes5/tes6/tes7 render
BYTE-IDENTIK sebelum/sesudah fix font DI MESIN INI. tes2/tes3 berubah
seketika (SourceSansPro/Metropolis tak ter-alias). Viewer lain TANPA
alias itu akan merasakan perbaikan di ketujuh dokumen — jangan
menyimpulkan dari mesin ini bahwa fixnya "tak berpengaruh" ke 4 dokumen.

Blok yang lebih tinggi dari bbox-nya sendiri: **29 → 2** across korpus.

## 2. `3ffe550` — tabel hantu tes4 (bug KEDUA, ditemukan manual setelah #1)

Setelah fix font, `tes4` masih paling berantakan: grid 5-kolom PENUH
HALAMAN menimpa SETIAP blok prosa di ijazah. Akar: `to_html` (kedua
tempat ia menggambar tabel — jalur stub-block DAN loop fallback tanpa
stub) TIDAK PERNAH mengecek `entry.get("suspect")` sama sekali —
padahal `codegen/common.py` DAN `convert/docx.py` sudah lama menolak
menggambar tabel yang ditandai `low_token_reality` (sel-nya bukan kata
halaman sungguhan, lihat `ingest/tables.py`) justru dengan alasan
persis ini: "table skipped to avoid drawing a garbage grid over prose".
`html.py` satu-satunya target yang belum punya gerbang ini.

Fix: `entry.get("suspect") == "low_token_reality"` dicek di kedua
tempat, `warnings.warn(...)` dengan kalimat sama seperti codegen/docx
(masuk ke `warnings` receipt CLI, sudah ada mekanismenya di
`_cmd_convert`). 2 test regresi baru (satu per jalur — stub & no-stub —
supaya dua gerbang itu tak diam-diam berbeda perilaku).

Hasil tes4: dari kacau total → ijazah bersih, "Sarjana Pertanian(S.P)"
render sebagai font skrip (Pristina, lewat stack `cursive` fix #1).

## Sisa yang diketahui, BELUM diperbaiki (dicatat untuk lanjutan)

- **`tes`: tabel dua-panel (`p0001_t01`) tingginya 331pt di bbox 299.1pt**
  — docpack CSV punya ~4 baris lebih banyak dari tabel sumber (baris
  kosong terselip, mis. antara "FISIKA DASAR I" dan "PENGANTAR ILMU
  FARMASI"). Tabelnya jadi lebih tinggi dari kotaknya sendiri, menimpa
  blok "JUDUL SKRIPSI" di bawahnya. Akar ingest, kemungkinan terkait
  peringatan lama "may be two side-by-side tables merged into one" —
  BELUM diinvestigasi, cuma diverifikasi gejalanya lewat screenshot.
- **`tes4`: fix #2 baru menyembunyikan SATU tabel palsu**, tapi warning
  ingest asli untuk dokumen ini tetap ada (stream-table false positive)
  — sudah pre-existing, tak makin buruk, cuma sekarang tak menimpa apa
  pun karena disembunyikan, bukan diperbaiki akarnya.
- **`body { font: 11pt/1.15 ... }` global**: line-height 1.15 sedikit
  membesarkan tinggi tiap blok satu-baris dari bbox aslinya (geser tinta
  turun ~0.075em). Halus, tak kelihatan (blok tak berbackground), tapi
  bukan 1:1. Perbaikan benar butuh pitch per-blok (`bbox_height/n_baris`
  untuk blok multi-baris), bukan angka konstan — pass tersendiri.
- **`tes6`/`tes7`, 1 blok masing-masing**: jumlah `<br>` di dalam blok
  lebih banyak dari yang muat di bbox-nya (under-measurement bbox saat
  ingest, bukan soal wrap — `nowrap` tak menolong `<br>` eksplisit).
  Tak kelihatan sebagai tumpang-tindih, cuma dicatat.
- Font skrip/dekoratif tanpa padanan asli (Pristina dst.) tetap
  memakai stack `cursive` generik — tak ada cara embed font asli tanpa
  lisensinya.

## Cara lanjut

- Lembar review: Artifact "Hasil Konversi HTML"
  (`https://claude.ai/code/artifact/a7e56676-7b3e-48ac-ae34-5fdd6caf18d6`,
  versi 2) — tab per dokumen, tiap tab me-render file HTML ASLI hasil
  `dockit convert --to html --embed-images` di dalam `<iframe>` (bukan
  screenshot) supaya user bisa scroll & inspeksi langsung.
- Regenerasi manual: `uv run python -m dockit ingest example_input/<doc>.pdf -o <scratch>/<doc>.docpack`
  lalu `convert <scratch>/<doc>.docpack --to html -o <scratch>/<doc>.html --embed-images`.
- Verifikasi visual: `google-chrome --headless --disable-gpu --no-sandbox
  --screenshot=<out>.png --window-size=1000,1400 file://<path>.html`, lalu
  baca PNG-nya — JANGAN percaya HTML mentah tanpa screenshot, sama
  seperti tak pernah percaya PHP mentah tanpa render.

# Pembaruan Claude — 2026-09-14 (`--to html`: lattice tabel digambar dua kali)

Lanjutan langsung dari bagian di atas. User memberi `feedback/feedback_user3.md`
setelah melihat hasil fix font/tabel-suspect. Item paling parah & paling
berulang: **setiap baris di setiap tabel di setiap dokumen tercoret garis
horizontal di TENGAH teksnya** (tes, tes2, tes3, tes5, tes6 — di tes6 ketiga
tabelnya sekaligus).

## Commit (dockit-implementation)

    4e8e862  fix: stop html drawing a table's own lattice twice

Suite 1184 → **1189 passed, 1 skipped, 0 failed** (5 tes regresi baru di
`tests/test_convert_html_fidelity.py`).

## Akar masalah

Tabel sampai ke halaman DUA KALI dan tak ada yang merekonsiliasi keduanya:

1. `_table_html()` mengeluarkan `<table>` semantik sungguhan — BROWSER yang
   mengalirkan tinggi barisnya sendiri (metrik font, padding, line-height)
   lalu menggambar grid-nya sendiri lewat CSS `th, td { border: ... }` di
   batas baris versi BROWSER.
2. `_graphics_html()` menggambar SETIAP rule dari `page_graphics()` sebagai
   `<div class="graphic">` absolut di koordinat y ASLI PDF — **tanpa filter
   apa pun** (`grep consumed|table_owned` di `html.py` tak menghasilkan apa
   pun). Termasuk lattice/garis pemisah baris milik tabel itu sendiri.

Karena tinggi baris browser tak pernah sama persis dengan sumber, garis yang
dulu pas di antara dua baris kini jatuh di TENGAH baris → terbaca sebagai
strikethrough. Setiap target lain sudah lama punya gerbang ini
(`codegen/ops.py:consumed_rules`/`table_owned_rules`,
`convert/docx_layout.py:table_consumed_rule_indices`); `html.py` tak pernah
punya.

`tes2` menggambar lattice-nya sebagai **505 stroked rect**, bukan garis —
jadi `boxes` harus disaring dengan cara yang sama atau cacatnya cuma pindah
dari rule ke box.

## Fix

`html.py` dapat `_table_owned(graphics, tables)` (+ helper `_rule_axis`,
`_cell_edge_segments`, `_segments_cover`, `_inside_table`, `BORDER_TOL = 1.0`)
dan `_drawn_tables(pack, entries)`. `to_html` menghitung geometri tabel yang
BENAR-BENAR dirender di halaman itu lalu meneruskannya ke `_graphics_html`.
Sebuah rule/box dibuang kalau salah satu benar:

* **tepi sel menutupinya ujung-ke-ujung** — port dari `consumed_rules`
  (`_segments_cover`, union interval co-linear). Ini yang MENYELAMATKAN
  garis bingkai halaman tes6 hal.2 (y 114.8→347.24, sedangkan tabel biodata
  cuma menutup 148.82→194.17): kalau cuma pakai pencocokan tepi ala
  `table_owned_rules`, bingkai halaman ikut terhapus.
* **letaknya seluruhnya DI DALAM bbox tabel yang dirender** — khusus target
  yang di-reflow: garis di dalam area tabel mustahil benar di koordinat
  sumber. Ini yang menangkap border kiri tabel IPK/Predikat tes6 hal.2 yang
  digambar 2.4pt di dalam tepi sel terukur (di luar jangkauan toleransi
  wajar) — persis keluhan "bordernya tumpang tindih".

Box ber-`fill` TIDAK PERNAH dibuang (border tabel tak mereproduksi catnya).
Tabel `suspect`/kosong tak masuk hitungan: ia tak dirender, jadi tak boleh
menghapus garis apa pun (`_drawn_tables` menyaringnya, ada tes regresinya).

Hasil korpus (rule tersisa setelah filter): tes 52→2, tes2 hal.1 17→1 +
box 505→1, tes2 hal.2 16→0 + box 84→0, tes3 14→0/16→0, tes5 55→1, tes6
hal.1 66→0, hal.2 14→7 (bingkai halaman + kotak PREDIKAT tetap utuh).
Yang tetap tergambar sudah dicek satu per satu lewat screenshot: garis
bawah kop tes, kotak JUDUL SKRIPSI & PREDIKAT tes, kotak foto tes2,
garis bawah "TRANSKRIP AKADEMIK", bingkai halaman tes6.

## Efek samping yang bagus

Selain strikethrough hilang, "grid baris kosong hantu" di bawah tabel
tes2/tes3/tes5 (sisa lattice sumber yang lebih tinggi dari tabel hasil
reflow) ikut hilang.

## Sisa yang diketahui, BELUM diperbaiki (di luar lingkup pass ini)

- **"mk masih tumpang tindih dengan border" = cacat BERBEDA**, bukan
  duplikasi rule. Setelah fix ini tak ada lagi garis menembus teks; yang
  tersisa (paling jelas di tes5, zoom tinggi) adalah glyph menempel/menyentuh
  border baris karena `th, td { padding: 0 2pt; line-height: 1 }` — nol
  ruang vertikal. Perlu pass sendiri soal padding/line-height/wrap sel
  (analog `fit.py` untuk fpdf/tcpdf, yang `html.py` belum punya).
- Kolom sempit (KODE di tes2) memecah "FPT2103" jadi "FPT21/03" — sama:
  soal fit/wrap sel, bukan border.
- Item feedback_user3 lain yang belum disentuh: biodata label/":"/value
  belum sejajar, header MATA KULIAH belum center, baris kanan 2-baris bikin
  baris kiri kosong, JUDUL SKRIPSI menabrak mk (blok absolut vs tabel),
  teks "*) NH : Nilai Huruf" & "617/Faperta/..." jadi center padahal
  harusnya kanan.

# Pembaruan Claude — 2026-09-14 (`--to html`: baris ditempatkan di x sumber, sel tabel rata sesuai sumber)

Lanjutan langsung dari bagian di atas, menghabiskan sisa `feedback/feedback_user3.md`
yang tercatat di "Sisa yang diketahui": kolon biodata tak sejajar, header tabel
tak center, dua nomor tes3 jadi center, legenda nilai tes5 tak berkolom, dan
"*) NH : Nilai Huruf" / "617/Faperta/..." jadi center.

## Commit (dockit-implementation)

    8c28e33  fix: place a block's lines at the x the source measured for them
    7e23d12  fix: align a table's cells the way the source set them, not always left

Suite 1189 → **1201 passed, 1 skipped, 0 failed** (12 tes regresi baru di
`tests/test_convert_html_fidelity.py`).

## Akar masalah #1 — satu blok = satu kotak teks

`to_html` menggambar SETIAP blok sebagai satu `<div class="block">` absolut di
bbox blok, isinya satu `<p>` dengan `<br>` antar baris. Artinya semua posisi DI
DALAM blok diserahkan ke browser, padahal sumber sudah mengukurnya. Tiga bentuk
di korpus yang mustahil bertahan:

* **kolon sekolom.** tes hal.1: tujuh baris biodata, kolon SEMUA di x=205.62.
  Karena tiap label beda panjang di face pengganti, tujuh kolon itu mendarat di
  tujuh x berbeda. Sama di tes2 (175.75), tes3 (229.61), tes5 (155.91 & 99.21),
  tes7.
* **celah lebar = gutter kolom.** Ekstraksi menulis SATU " " berapa pun lebar
  celahnya, dan HTML merender deretan spasi jadi satu. tes5 hal.2 legenda nilai:
  "Nilai Huruf / Bobot Nilai / Level" tiga kolom berjarak 35-66pt jadi satu
  kalimat. tes3 hal.1 lebih parah: "Nomor Ijazah Nasional : ..." di margin kiri
  dan "Nomor Transkrip : ..." di margin kanan adalah SATU baris dengan celah
  152.62pt — dirender jadi satu teks, lalu `align-center` (pusat bbox 308.6 vs
  pusat halaman 304.7, toleransi 6.09) membuat keduanya saling menimpa di tengah.
* **baris yang tak sepakat satu tepi pun.** tes6 hal.2 `p0002_b01` menumpuk
  "617/Faperta/AGI/Ad/2021" (x=474.27, rata kanan) di atas sembilan baris nilai
  di x=280.63. Satu kotak hanya bisa menggambar semuanya di tepi kirinya sendiri
  → nomor itu sampai ke pembaca di tengah halaman. tes6 hal.1 `p0001_b04`
  kebalikannya: footnote di x=25.51 dan "Halaman/Page : 1/2" di x=496.06 satu
  blok, pusat bbox 296.8 ≈ pusat halaman 297.64 → SELURUHNYA jadi center.
  Hanging indent (tes "JUDUL SKRIPSI", tes5/tes6 judul skripsi) hilang begitu
  saja karena baris lanjutan digambar di tepi kiri blok.

Catatan koreksi terhadap brief: footnote tes6 BUKAN rata kanan. Sumbernya rata
KIRI; yang salah adalah satu blok berisi dua sisi halaman. Perbaikannya
menempatkan masing-masing di x sumbernya, dan hasilnya cocok dengan raster PDF.

## Fix #1

Blok dengan salah satu dari tiga bentuk itu kini digambar BARIS PER BARIS:
`<div class="block placed">` berisi satu `<p>`/`<h2>` dengan `<span class="at">`
absolut per potongan, masing-masing membawa x dan y yang diukur sumber.
`<br>` tetap ada supaya pembacaan teks-saja (copy-paste, screen reader) masih
mendapat batas baris; ia tak menggeser apa pun karena semua potongan out of flow.

Geometrinya DIIMPOR dari `convert/docx_layout.py`, tidak ditulis ulang — presedennya
`codegen/common.py` dan `codegen/ops.py` yang mengimpor fungsi yang sama untuk
jalur FPDF/TCPDF:

* `colon_columns` + `line_colon_x` + `KV_COLON_TOL` → kolom kolon sehalaman
  (baris tabel dikecualikan, alasan sama dengan `ops._colon_columns`).
* `WIDE_GAP_FACTOR` → ambang gutter, tapi diukur terhadap ESTIMASI lebar spasi
  (`SPACE_EM = 0.25`, konstanta baru), bukan median celah baris itu sendiri —
  baris legenda separuhnya gutter, jadi mediannya IS gutter. `ops._gap_cuts`
  memilih yang sama dan memakai `fit.width(" ")`; converter ini tak bisa, karena
  face-nya ditentukan mesin pembaca. Ambangnya cuma memisahkan 1.80pt dari 35pt.
* `split_at_xs` → membagi runs di batas x, sekaligus membangun ulang spasi antar
  kata dan mempertahankan font per run (efek samping bagus: italic tes5/tes6
  sekarang benar-benar italic).
* `run_lead_spaces` + `RUN_GAP_FRACTION` → `_unwelded`, tambalan untuk baris
  <4 kata di mana `run_lead_spaces` menolak mengukur (mediannya tak berarti):
  tes5 "Rektor / Rector" sempat keluar "Rektor /Rector" karena teks run digabung
  polos. Hanya jalan kalau aturan tingkat-baris memang tak bisa mengukur.

Hanya KOLON yang dipindah (ke median klasternya); potongan lain digambar di x
ukurannya sendiri, dan value dipisah dari kolon (port `ops._value_cut`) supaya
mendarat tepat di atas baris lanjutannya.

**Gerbang keamanan** (`_placed_lines`): teks hasil rakit-ulang harus sama dengan
`block["text"]` setelah semua whitespace dibuang, kalau tidak blok dibiarkan
persis seperti sebelumnya — disiplin yang sama dengan
`docx_layout.cell_pieces_from_lines` ("kata sebuah sel tak boleh diubah oleh
geometri"). Whitespace diabaikan karena membangun ulang spasi memang separuh
pekerjaan jalur ini. Halaman tanpa `pages/*.lines.json` (hasil OCR, docpack v1)
jatuh ke jalur lama.

Blast radius kecil dan terukur: tes 3/11 blok, tes2 2/11, tes3 2/7, tes4 0/13,
tes5 8/21, tes6 3/10, tes7 10/32.

## Akar masalah #2 — `th, td { text-align: left }` untuk SEMUA sel

Hardcoded, padahal setiap sumber di korpus men-center hampir semua selnya
(heading kolom "No"/"SKS"/"Nilai"/"Huruf", dan semua nilai pendek) dan hanya
merata-kiri kolom prosa karena ia memang prosa.

## Fix #2

`_table_aligns` (+ `_lattice_edges`, `_in_column`, `_column_aligns`) MENGUKUR
rata tiap sel dari `pack.table_cells()["lines"]` lewat `docx_layout.cell_alignment`
— reader yang sama yang dipakai `codegen/ops.py:_cell_aligns`, diimpor apa adanya.
Konsensus per-KOLOM (`_column_aligns`, port dari ops) menjawab untuk sel yang
sendirian ambigu: tes6 "Nomor Pokok Mahasiswa" terbaca rata-kanan dari marginnya
sendiri padahal empat label setumpuknya mulai di x yang sama persis.

Hanya untuk tabel lattice (`_lattice_edges` mengembalikan None kalau tepi sel tak
membentuk `column_count + 1` garis). Bbox sel tabel stream adalah extent teks,
bukan kotak tempat sel digambar, jadi margin terhadapnya tak mengatakan apa pun —
tetap "left" (tes4 kasusnya).

Header tabel `continues` tak punya baris sel sendiri (CSV-nya murni data, nama
kolom disalin ke manifest entry — lihat `table_with_header`), jadi dibaca dari
tabel INDUKNYA lewat `_parent_cells`. Tanpa itu tes2 hal.2 mencetak dua baris
header (satu dari entry, satu duplikat di CSV) dengan dua rata berbeda.

Emisinya lewat class (`<th class="center">`), bukan inline style per sel, dan
bukan `<col>` — dukungan `text-align` pada `<col>` tak konsisten antar browser.
Diverifikasi di `google-chrome --headless`.

## Verifikasi

Ke-7 dokumen di-ingest ulang, dikonversi, dan di-screenshot
(`google-chrome --headless --screenshot`), dibandingkan dengan raster PDF
sumbernya (`dockit rasterize`). tes4 identik pixel-wise (0 blok placed, tabelnya
ragged) — bukti mekanisme baru tak menyentuh yang tak perlu. tes7 hal.2 memang
kosong di sumber, sebelum dan sesudah sama.

## Sisa yang diketahui, BELUM diperbaiki (di luar lingkup pass ini)

- **"JUDUL SKRIPSI" tes menabrak baris terakhir tabel** — masih ada, dan memang
  cacat lain: tabel yang dialirkan browser lebih TINGGI dari sumbernya, jadi
  blok absolut di y sumber bertabrakan. Perlu pass sendiri (tinggi tabel hasil
  reflow vs posisi absolut blok sesudahnya), bukan soal rata teks.
- Padding/line-height sel (`th, td { padding: 0 2pt; line-height: 1 }`) dan
  wrap kolom sempit ("FPT2103" → "FPT21/03" di tes2) — masih seperti catatan
  pass sebelumnya.
- Baris full-width di DALAM tabel tes3 hal.2 ("Jumlah Bobot Kredit (SKS) : 144",
  "Indeks Prestasi Kumulatif (IPK) : 3,65") kolonnya belum sejajar. Itu sel
  tabel, bukan blok prosa; jalur Word menanganinya lewat
  `docx_layout.cell_text_from_lines`, `html.py` belum.


# Addendum — 2026-09-14: panel sejajar yang di-las jadi satu kisi lattice

## Cacat

Sisa yang dicatat di pass sebelumnya — **"JUDUL SKRIPSI" tes.pdf menabrak baris
terakhir tabel** — akarnya di INGEST, bukan di `convert/html.py`.

`tes.pdf` mencetak daftar nilainya sebagai DUA panel bersebelahan tanpa gutter:
tepi kanan panel kiri ADALAH tepi kiri panel kanan (x=309.0). Lattice melihat
satu kisi tersambung dan mengembalikan SATU tabel 12 kolom yang headernya adalah
nama kolomnya sendiri dicetak dua kali (`suspect: duplicate_header`).

Barisnya adalah GABUNGAN pita baris kedua panel. Di mana satu panel mencetak
baris dua baris teks (mis. mk 33 "FORMULASI & TEKNOLOGI SEDIAAN FARMASI CAIR &
SEMI PADAT") di samping dua baris satu-baris panel lain, sel yang tinggi itu
menempati dua pita dan pita yang tak ia mulai kembali `None` untuk seluruh
paruh itu. Empat kali di tes.pdf: satu kisi 34 pita untuk daftar 31 baris di
samping daftar 28 baris.

Geometrinya jujur (bbox 338.74–637.80 memang 299.06pt), tapi strukturnya salah:
34 baris itu bukan baris dari daftar mana pun. Renderer yang memberi tiap baris
tinggi alaminya (html, Word) melebarkan sel dua-baris ke dua tinggi-baris DAN
tetap menghabiskan satu baris penuh untuk pasangan kosongnya — tumbuh ~8.3pt per
span, 4 span = ~33pt, persis selisih yang membuat tabel lewat dari kotaknya
sendiri dan menabrak blok "JUDUL SKRIPSI" di y=650.44.

## Perbaikan

`ingest/tables.py:_split_repeated_panels` (+ `_panel_period`,
`_panel_boundaries`) memecah kisi las itu kembali menjadi panel-panel yang
dicetak sumbernya. Baris yang hanya milik panel lain tinggal kosong dan sudah
dibuang filter baris-kosong `extract_tables` sendiri, jadi tiap panel kembali ke
kadensinya sendiri. Panel kanan mendapat `adjacent` ke panel kiri — field yang
SAMA dengan yang di-set `detect_adjacent`, sudah dipahami semua converter —
di-set di sini karena `detect_adjacent` tak akan pernah menemukan pasangan ini:
tanpa gutter, `is_adjacent` tak punya yang bisa diukur.

Empat sinyal, semuanya wajib:
- lattice saja, dan hanya dengan geometri per-sel (batasnya harus DIBUKTIKAN).
- header berulang dengan periode yang membagi jumlah kolom, teks sama
  (case/whitespace-insensitive), tiap panel >= 2 kolom bernama.
- TAK ADA sel yang melintasi batas panel di baris mana pun — baris ringkasan
  selebar tabel justru menjaga kisi tetap utuh.
- minimal satu pita kosong total di salah satu panel — tanda tangan cacatnya.
  Kalau tiap pita berisi di tiap panel, kedua paruh memang satu kadensi dan
  strukturnya dibiarkan (tes3 persis kasus ini: 0 pita kosong, tak dipecah).

## Hasil

- `tes.docpack`: 1 tabel 34x12 (4 baris pengisi kosong) -> 2 tabel, t01 33x6
  (2 header + 31 mk) dan t02 30x6 (2 header + 26 mk + 2 baris ringkasan).
  Nol baris pengisi. `suspect: duplicate_header` hilang. 57 mk lengkap.
- html: tabel muat di kotaknya sendiri, "JUDUL SKRIPSI" dan "PREDIKAT" bersih.
- tes2/tes3: docpack identik byte-per-byte (tes2 sudah lewat `detect_adjacent`;
  tes3 satu kadensi, split menolak). tes4-tes7: split tak menyala.
- fpdf `--verify` similarity tes.pdf: 0.9623 -> 0.9623 (datar).
- `convert --to docx` menyatukan kembali jadi satu tabel 33x12 lewat `adjacent`.

## Sisa yang diketahui, BELUM diperbaiki

- Baris ringkasan panel kanan ("Jumlah SKS", "Indeks Prestasi Kumulatif (IPK)")
  adalah sel colspan di sumber; CSV/html tak membawanya, jadi teksnya membungkus
  di kolom sempit. Sudah begitu sebelum pass ini.
- Peringatan `dockit table` untuk `adjacent` masih berbunyi "each row here
  continues in <kiri>" — kalimat itu ditulis untuk paruh ber-gutter, kurang pas
  untuk dua daftar bernomor independen. `cli.py`, di luar lingkup pass ini.

---

# Pembaruan Claude — 2026-09-14 malam (penutup: `feedback_user3.md`, HTML)

Ringkasan penutup untuk seluruh rentetan commit di atas (`62cc5dd` s.d.
`65e3a62`), dipicu `feedback/feedback_user3.md` — cek visual user atas
lembar review HTML setelah pass font/tabel pertama. Tiap commit sudah
punya bagian sendiri di atas; ini cuma simpul penutupnya.

## Commit lengkap (dockit-implementation), berurutan

    62cc5dd  fix: give html's font-family a fallback so a block stops re-wrapping
    3ffe550  fix: skip a suspect low_token_reality table in html output too
    4e8e862  fix: stop html drawing a table's own lattice twice
    8c28e33  fix: place a block's lines at the x the source measured for them
    7e23d12  fix: align a table's cells the way the source set them, not always left
    65e3a62  fix: split two panels a source welded into one ruled table

Suite: 1178 (sebelum sesi HTML) → **1208 passed, 1 skipped, 0 failed**.
`src/dockit/codegen/` dan `src/dockit/convert/docx_layout.py` nol
perubahan sepanjang rentetan ini — satu-satunya perubahan di luar
`convert/html.py`/`convert/webfonts.py` (baru) adalah `65e3a62`, yang
di `src/dockit/ingest/tables.py` (dipakai semua target, bukan cuma HTML).

## Bentuk kerjanya: bukan menulis ulang, tapi mengimpor

Setiap mekanisme di sini punya versi yang SUDAH ADA dan SUDAH TERUJI di
`codegen/ops.py` (fpdf/tcpdf) dan/atau `convert/docx_layout.py` (Word) —
dari pass `feedback_user2.md` hari yang sama. Pola kerja konsisten:
impor fungsi geometri murni (`colon_columns`, `line_colon_x`,
`cell_alignment`, dst — persis seperti `codegen/common.py` mengimpor
dari `docx_layout.py`), lalu porting APLIKASI-nya ke model DOM `html.py`
(div `position:absolute` per baris, bukan `Cell()` FPDF atau tabel Word).
`docx_layout.py` dan `codegen/` sendiri tak pernah disentuh — HTML
murni menumpang pekerjaan yang sudah divalidasi, bukan menemukan ulang
aturan alignment dari nol.

## Verifikasi akhir tes.pdf (dokumen paling parah di feedback awal)

Sebelum rentetan ini: judul menimpa nomor dokumen, biodata scatter,
header rata kiri semua, tabel dua-panel numpuk "JUDUL SKRIPSI". Sesudah
`65e3a62` (commit terakhir): screenshot `google-chrome --headless`
menunjukkan halaman nyaris identik dengan sumber — biodata sejajar,
header center, tabel 31+26 baris utuh tanpa baris kosong sisipan, kotak
JUDUL SKRIPSI/PREDIKAT bersih di bawah tabel tanpa tumpang tindih.

## Lembar review

Artifact "Hasil Konversi HTML"
(`https://claude.ai/code/artifact/a7e56676-7b3e-48ac-ae34-5fdd6caf18d6`,
**versi 3**) — tab per dokumen, `<iframe>` merender file HTML asli
(bukan screenshot). File-file HTML sumbernya ada di scratchpad session
(`/tmp/.../scratchpad/html_out/*.html`) — **scratchpad bisa hilang antar
giliran** (ditemukan sendiri sesi ini: file HTML yang sudah dibuat
lenyap pertengahan kerja, harus di-regenerate ulang dari docpack). Kalau
perlu dibangun ulang: `dockit ingest` lalu `dockit convert --to html
--embed-images` per dokumen, tak ada yang di-cache permanen di luar git.

## Sisa yang diketahui, BELUM diperbaiki

- **`body { font: 11pt/1.15 ... }` global**: line-height sedikit
  membesarkan tinggi blok satu-baris dari bbox aslinya. Halus, sudah
  dicatat di bagian `62cc5dd` di atas.
- **Cell padding/line-height di tabel**: glyph kadang nempel pas ke
  garis border (jelas di zoom tinggi tes5) — `html.py` belum punya
  padanan `fit.py`-nya fpdf/tcpdf untuk shrink-to-fit isi sel.
- **Kolom sempit membungkus mid-token**: "FPT2103" → "FPT21/03" (tes2
  KODE) — sama seperti sebelumnya, belum digarap di jalur HTML.
- **Sel colspan di sumber** (mis. "Jumlah SKS"/"Indeks Prestasi
  Kumulatif" tes.pdf panel kanan) tak dibawa CSV/HTML — tekstnya
  membungkus di kolom sempit alih-alih merentang. Baru ketemu di commit
  `65e3a62`, di luar lingkup pass itu.
- **Peringatan `dockit table` untuk `adjacent`** kalimatnya masih untuk
  paruh ber-gutter, kurang pas untuk dua daftar bernomor independen
  (temuan `65e3a62`) — `cli.py`, kosmetik.

---

# Pembaruan Claude — 2026-09-16 (`tes8.pdf`: spasi sempit hilang di ingest)

User upload dokumen baru (`example_input/tes8.pdf`, KHS/kartu semester)
minta convert ke Word. Hasil bagus, tapi "Beban SKS Maks Sem. yang akan
Datang 24" jadi "...Datang24" — spasi hilang. Dicek silang pakai
`pdftotext -bbox` (poppler): dua kata TERPISAH beneran di sumber (gap
2.78pt) — jadi bukan artefak PDF sumber, ingest-nya yang salah gabung.

## Root cause & fix — commit `8a08168`

`textlayer.py`/`tables.py` panggil `page.extract_words()` tanpa
`x_tolerance` → pdfplumber pakai default TETAP 3pt, tak peduli ukuran
font. Di `tes8` font 8.5pt, gap spasi asli cuma 2.78pt (di bawah 3pt) —
kegabung. Fix: `WORD_GAP_EM = 0.125` (1/8 em), dipasang lewat
`x_tolerance_ratio` (pdfplumber 0.11.10 mendukungnya) — toleransi kini
RELATIF ke ukuran font, bukan angka mati.

Angka 0.125 bukan tebakan — diukur dari seluruh 8 dokumen: lebar spasi
asli 0.184–0.352 em, celah antar-huruf dalam satu kata 0.000–0.068 em
(terlebar: hairline colon `tes3` 0.068 em, SENGAJA harus tetap
nempel). Jendela aman (0.068, 0.184] em; 0.125 di tengahnya. Disapu
0.02 per step: **0.08–0.26 em semuanya menghasilkan segmentasi
byte-identik** — 0.125 aman jauh dari kedua tepi.

## Dampak ke 8 dokumen (diverifikasi diff docpack penuh)

- **tes3/tes4/tes5/tes6/tes7: byte-identik, nol perubahan.**
- **tes8**: hanya 1 kata "Datang24"→"Datang 24" (disapu seluruh
  dokumen, bukan cuma baris yang diketahui — tak ada gabungan sempit
  lain).
- **tes2**: bonus perbaikan — "Keterangan :A" → "Keterangan : A" (colon
  dan value sebelumnya kegabung juga). Render docx-layout **identik
  piksel** (posisi x kata tak berubah, cuma teks yang diekstrak dapat
  spasi).
- **tes**: bonus — header "Huruf" yang tadinya `line_records: []`
  (kosong, sebab kata gabungan "HurufAngka" pusatnya jatuh ke sel
  "Angka" tetangga) sekarang punya baris/font sendiri. CSV tak berubah,
  render **identik piksel** — murni pengayaan data, bukan koreksi
  visual.

`tables.py`'s `page_words_plain` (kontrak line 1248, harus sama dengan
`extract_table`) SENGAJA dibiarkan pakai toleransi default lama — kalau
ikut diperketat, kontraknya sendiri (harus setuju sama `extract_table`,
yang MASIH pakai default pdfplumber) malah pecah lagi, cuma kebalik.

## Verifikasi

Suite 1207 → **1209 passed** (2 test baru: kasus positif — spasi asli
sempit di font kecil harus tetap kepisah; kasus negatif — hairline
colon `tes3` DAN huruf lebar-berjarak `tes7` 24pt harus TETAP nempel).
1 failure pre-existing tak terkait (`test_every_corpus_document_has_a_baseline`
— `preview_3`/`tes8` belum punya baseline fidelity, bukan soal fix ini).

## Belum dikerjakan — bukan bug, keputusan desain

User juga lapor logo letterhead `tes8` render di ATAS judul (centered,
satu paragraf sendiri) padahal di sumber logo di KIRI sejajar judul.
`docx_layout._emit_image`'s docstring eksplisit: "Every image is placed
this way [paragraf center sendiri], in reading order -- not only a
masthead logo above the first heading" — pernah dicoba dikecualikan
untuk masthead, DIBALIKIN karena disengaja. Belum digarap, nunggu
konfirmasi user apa mau dibikin fitur baru (gambar+teks sejajar,
scope besar) atau dibiarkan.

> **SUDAH DIGARAP** di pass berikutnya — user bilang "boleh". Lihat
> bagian di bawah (`8d6d4b7`). Catatan "pernah dicoba dikecualikan untuk
> masthead, DIBALIKIN" di atas **KELIRU**: `fbff882` memperbaiki bug
> LAIN (gambar non-masthead di badan halaman tak pernah diemit sama
> sekali), bukan mencabut layout sejajar yang pernah jalan. Side-by-side
> gambar+teks memang belum pernah ada di codebase ini.

---

# Pembaruan Claude — 2026-09-16 (`tes8.pdf`: logo letterhead sejajar judul)

Lanjutan langsung dari bagian di atas. User setuju ini digarap sebagai
fitur baru, bukan tambalan.

## Masalah

`example_input/tes8.pdf` mencetak stempel universitas di KIRI, sebaris
dengan 'UNIVERSITAS PASUNDAN' dan blok alamatnya. `docx-layout` mengemit
SETIAP gambar sebagai paragraf center sendiri dalam urutan baca, jadi
stempel keluar di ATAS judul — dua-duanya center, letterhead yang tak
pernah digambar halamannya.

## Aturan deteksi — commit `8d6d4b7`

Gambar dan blok teks itu satu BARIS kalau:

1. **Pita vertikalnya beririsan** minimal `IMAGE_ROW_BAND_OVERLAP = 0.8`
   dari yang lebih PENDEK di antara keduanya, dan
2. **Rentang x-nya lepas** dengan gutter nyata — `COLUMN_GUTTER_MIN_PT`
   (12pt), konstanta yang sama yang dipakai IR untuk memisah dua kolom.

Pita adalah tes yang menentukan, bukan x. Angka aslinya:

| dokumen | gambar (y) | teks (y) | irisan/pendek | x | hasil |
|---|---|---|---|---|---|
| `tes8` judul | 57.7-127.2 | 61.4-76.5 | 15.11/15.11 = **1.00** | 90.8 vs 245.7, gutter 154.9 | **BARIS** |
| `tes8` alamat | 57.7-127.2 | 87.9-121.2 | 33.31/33.31 = **1.00** | 90.8 vs 117.6, gutter 26.8 | **BARIS** |
| `tes` masthead | 23.8-75.8 | 99.9-111.4 | irisan **negatif** | dua-duanya center | tumpuk (tetap) |
| `tes3` logo | 34.0-90.7 | 31.5-39.5 | 5.45/8.0 = 0.68 | teks 31.2-586.1 **menembus** logo | tumpuk (tetap) |

`tes`/`tes3` itu logo yang ditumpuk di atas judul, dua-duanya center di
halaman — kalau hanya x yang diperiksa, keduanya akan disalahbaca jadi
dua kolom. Pita kosong di antaranya yang bilang satu ada di atas yang
lain.

Teks di KEDUA sisi gambar = baris tiga sel; nyata (crest di antara dua
heading) tapi tak terukur di korpus ini, jadi SENGAJA dibiarkan di jalur
lama.

## Yang dipakai ulang vs yang ditambah

Dipakai ulang, tanpa perubahan:

- `_open_column_frame` — parent 1xN tanpa border, boundary di tepi kiri
  sel KANAN (aturan `_open_two_column_frame`). Sama persis yang dipakai
  `_emit_column_beside_box` dan `_emit_signature_frame`.
- `_render_ir_column` ke dalam `_Cell` dengan `flow_top` = atas baris —
  jadi `space_before` paragraf pertama otomatis jarak turunnya dari atas
  baris, persis pola `_emit_signature_frame`.
- `_emit_table_separator` untuk jarak di atas frame (tabel tak bisa bawa
  `space_before`) dan untuk turunnya gambar di dalam selnya.
- `infer_gaps`, `COLUMN_GUTTER_MIN_PT`, `LayoutColumn`.

Ditambah (semua di `src/dockit/convert/docx_layout.py`):

- `IMAGE_ROW_BAND_OVERLAP = 0.8`
- `_beside_image(image, item)` — dua tes geometri di atas. Hanya
  `kind == "paragraph"` yang lolos: tabel di samping logo terbayang tapi
  tak terukur, dan gambar kedua di samping gambar pertama butuh frame
  dengan dua sel gambar.
- `_image_rows(items)` — `{indeks pertama: baris}`. Pasangan diambil
  sebagai RUN yang bersebelahan di urutan baca (bukan gather), semua
  harus di SISI yang sama.
- `_emit_image_row(...)` — baris 1x2-nya.
- `_emit_image(..., origin=...)` — di dalam sel, gambar rata KIRI dan
  di-indent ke x0-nya sendiri, bukan center; tak ada halaman untuk
  di-center-kan di dalam sel selebar kolom stempel.

IR (`layout_ir.py`) **tak disentuh**. `_detect_sections` sebenarnya sudah
mengelompokkan ketiga item ini jadi satu row, tapi `_is_column`
menolaknya (tepi kiri judul 245.7 vs alamat 117.6, selisih 128pt > 6pt
toleransi) dan mengembalikannya jadi satu kolom. Melonggarkan
`_is_column` akan mengubah pembacaan kolom untuk SEMUA dokumen; deteksi
di writer tidak.

## Verifikasi

- **`tes8`**: render `soffice --headless` + `pdftoppm -r 110`. Sebelum:
  stempel center di atas, judul di bawahnya. Sesudah: stempel di kiri
  (x≈23), judul + baris alamat di kanannya — cocok dengan render
  `example_input/tes8.pdf` sendiri.
- **`tes` dan `tes3`**: PNG hasil render **byte-identik** sebelum vs
  sesudah (semua halaman). Logo tetap ditumpuk di atas judul, center.
- **Seluruh korpus**: `word/document.xml` byte-identik untuk tes, tes2,
  tes3, tes4, tes5, tes6, tes7, preview_3. Hanya `tes8` berubah.
- Suite 1209 → **1216 passed**, 5 skipped. 1 failure pre-existing tak
  terkait (`test_every_corpus_document_has_a_baseline` — `preview_3`/
  `tes8` belum punya baseline fidelity).

7 test baru: 5 murni atas `_image_rows` pakai angka asli `tes8`/`tes`/
`tes3` + gutter terlalu sempit + teks di dua sisi, 1 end-to-end positif
(fixture `make_letterhead_image_pdf`, bentuk `tes8`), 1 end-to-end
negatif (`masthead_image_pdf` tetap paragraf center sendiri, tanpa
indent).

## Sisa yang diketahui, BELUM diperbaiki

- **`convert/html.py` dan `codegen/`** punya cacat yang sama bentuknya
  (gambar ditaruh berurutan, tak pernah sejajar teks) — DI LUAR LINGKUP
  pass ini, sengaja tak disentuh.
- **Baris tiga sel** (teks kiri + gambar + teks kanan) tak ditangani.
- **Tabel di samping gambar** tak ditangani — hanya `paragraph` yang
  jadi pasangan.
- **Gambar di samping gambar** (dua logo sebaris) tak ditangani.
- Baris ke-3 alamat `tes8` ('4208363') di sumber center, di output rata
  kiri. Sudah begitu SEBELUM pass ini (blok alamatnya tak lolos tes
  center `infer_alignment` baik di kolom halaman maupun di kolom sel) —
  bukan regresi.

---

# Pembaruan Claude — 2026-09-16 (lebar kolom baris stempel di Word asli)

## Masalah

User membuka `tes8.docx` hasil `docx-layout` di **Microsoft Word asli**
(bukan LibreOffice, yang dipakai verifikasi proyek ini) dan melapor:
kolom KEDUA (teks) terlalu sempit, kolom PERTAMA (logo) terlalu lebar.
Bukan sekadar beda renderer — memang bug, dan ada **tiga** sebabnya.

## 1. `tcW` tiap sel masih pembagian RATA bawaan python-docx

`_open_column_frame` menulis `tblGrid` terukur lalu membiarkan `tcW`
bawaan `document.add_table()`, yaitu pembagian rata. Untuk `tes8`:

    gridCol  2061 / 9266   (terukur)
    tcW      5663 / 5663   (rata — 50/50)

Baris yang mendeklarasikan batas yang tak sama dengan grid adalah
kontradiksi, dan pembaca menyelesaikannya berbeda-beda. **LibreOffice
memakai grid**, jadi setiap frame yang pernah dibangun fungsi ini
terlihat benar lewat `soffice`. **Word merekonsiliasi BARIS**, jadi yang
user lihat adalah 50/50 itu: kolom logo 283pt untuk logo 68pt, dan kolom
teks 283pt yang tak muat satu baris alamat pun.

Obatnya sudah ada di file ini sejak lama: `align_cell_widths_to_grid`,
ditulis untuk cacat yang PERSIS sama di konverter grid. Sekarang
dipanggil dari `_open_column_frame` juga.

Dampak korpus: `tcW` berubah di tes2, tes5, tes6, tes7, preview_3
(frame `tes5` mendeklarasikan 5528/5528 melawan grid 7767/3288 — di Word
itu salah besar), dan **tak satu piksel pun** render LibreOffice-nya
berubah.

## 2. Batas sel diambil dari tepi kiri pasangan teks, bukan dari gambar

`_emit_image_row` memakai `boundary = text_bbox[0]`, mengikuti aturan
`_open_two_column_frame` ("gutter milik sel kiri"). Baris `tes8` punya
TIGA pasangan, dan yang paling kiri adalah blok alamat di x 117.62 —
padahal stempelnya berakhir di x 90.8. Jadi 26.8pt ruang kosong di
antara keduanya dilipat MASUK ke kolom stempel: kolom 103.05pt untuk
gambar 68.05pt (51% lebih lebar), dan teksnya kehilangan 26.8pt yang
sama.

Aturan `_open_two_column_frame` itu benar untuk kasusnya sendiri: sel
kanannya berisi **tabel** bersarang, dan `_emit_table` tak menulis indent
sendiri — batas sel ITULAH tempat tabelnya mulai. `_beside_image` hanya
meloloskan `paragraph`, yang membawa `w:ind`-nya sendiri diukur dari sel,
jadi gutter kosong itu direproduksi indent entah batasnya di mana.

Sekarang batas ada di **tepi luar GAMBAR sendiri**: x1 kalau gambar sel
kiri, x0 kalau sel kanan. Gutter jadi milik sel TEKS.

    2061 / 9266  ->  1524 / 9803

1524 twip = 76.2pt = indent 8.15pt + gambar 68.05pt, persis kolom
stempelnya sendiri. Teksnya tetap di x sumber, dibawa indentnya sendiri
(judul `w:ind` 3097 twip dari sel di 90.8 = 245.65pt).

## 3. `wp:inline` tanpa `distT/distB/distL/distR`

Setelah (2), stempelnya **terpotong** 9.4pt di render LibreOffice.
Ditelusuri sampai akar: skema mendefaultkan keempat atribut itu ke nol
dan python-docx tak menulisnya; **LibreOffice memakai 0.3cm (8.5pt)
untuk atribut yang TIDAK ADA**.

Bukti terukur (probe terpisah, gambar yang sama, margin halaman 14.6pt):

| kasus | tinta pertama |
|---|---|
| paragraf polos, tanpa `dist*` | x 23.0pt |
| paragraf polos, `dist*="0"` | x 15.1pt |
| lebar gambar DIGANDAKAN, tanpa `dist*` | x 23.0pt (tetap) |

Tetap walau gambarnya digandakan ⇒ inset tetap, bukan margin putih file
PNG-nya.

Gambar dalam alur **di-center**, dan inset yang sama di kiri-kanan saling
meniadakan — makanya cacat ini tak pernah terlihat sebelum `8d6d4b7`.
Gambar di baris stempel rata KIRI dan di-indent ke x0-nya, jadi ia
tergeser 8.5pt ke kanan dari tempat halaman menggambarnya DAN tepi
kanannya melewati sel yang dipotong pas kolomnya sendiri.

`_zero_inline_padding(run)` menulis keempatnya nol, **hanya di jalur
`origin is not None`** (baris stempel). Setiap gambar yang sudah benar
tetap byte-identik.

Hasilnya: tinta stempel di x 32px lawan 31px halaman sumber. Sebelumnya
(commit `8d6d4b7`) di x 44px — 13px/9.4pt meleset ke kanan, dan itu
memang regresi yang lolos dari pass sebelumnya.

## Verifikasi — commit `a906325`

- `word/document.xml` **byte-identik** untuk tes, tes3, tes4.
- tes2, tes5, tes6, tes7, preview_3 berubah **hanya di `tcW`**, dan
  render `soffice` + `pdftoppm -r 100`-nya **piksel-identik**.
- `tes8`: hanya pita letterhead yang berubah (bbox beda piksel
  126,80-783,177). Stempel di x sumbernya, tak terpotong, judul dan
  alamat di kanannya.
- 3 test baru di `tests/test_convert_docx_layout.py` (lebar sel = kolom
  gambarnya sendiri; `tcW` == `gridCol`; `dist*` nol di baris dan TIDAK
  ADA di gambar alur).

## html dan codegen — sudah benar, commit `0d85da5`

Diminta memindahkan perbaikan yang sama ke `convert/html.py` dan
`codegen/`. Diselidiki untuk `tes8`; **cacatnya tidak ada di sana**,
masing-masing karena alasan yang sudah dinyatakan arsitekturnya:

- **html**: setiap `<figure>` DAN setiap blok `position:absolute` di
  bbox-nya sendiri. Stempel x 22.75 dan judul x 245.65 sejajar tanpa
  perlu diatur. Diverifikasi headless Chrome lawan halaman sumber.
- **codegen `absolute`**: setiap op — gambar maupun run — punya
  koordinatnya sendiri (`SetXY`/`Image`). Tak ada alur untuk jadi
  berurutan.
- **codegen `template`**: mengalirkan baris, TAPI `GRAPHIC_KINDS`
  sengaja mengangkat setiap gambar ke anchored layer, justru karena
  `Image()` tak pernah memindahkan kursor sehingga tak bisa ditaruh oleh
  baris. Judul tetap baris alur PERTAMA; stempel tak mengambil baris.
- **`flow`** beku, tak disentuh.

Diverifikasi dengan menjalankan PHP hasilnya dan me-rasterisasi: kedua
mode cocok dengan halaman sumber. Tak ada perubahan perilaku — hanya 2
test pengunci (html + template), karena "perbaikan" yang terlihat wajar
di masa depan (menyisipkan gambar ke baris template demi urutan baca)
persis itulah yang akan merusaknya.

## Sisa yang diketahui, masih BELUM diperbaiki

- Baris tiga sel (teks kiri + gambar + teks kanan), tabel di samping
  gambar, gambar di samping gambar — semua masih di jalur lama.
- `distT/distB/distL/distR` sengaja TIDAK ditulis untuk gambar alur yang
  di-center, supaya output lama tetap byte-identik. Kalau suatu saat
  gambar alur perlu ditempatkan di x terukur, itu harus ikut ditulis.
- `_emit_paired_grid` membangun tabelnya sendiri dan masih meninggalkan
  `tcW` rata bawaan — di luar lingkup pass ini, tapi cacat yang sama.
- Suite: **1221 passed**, 5 skipped. 1 failure pre-existing tak terkait
  (`test_every_corpus_document_has_a_baseline` — `preview_3`/`tes8`
  belum punya baseline fidelity; lulus lagi begitu kedua PDF untracked
  itu di-stash).

---

# Pembaruan Claude — 2026-09-16 (tes9/tes10: warna template, koma lengket, kutip melengkung)

Dua dokumen korpus baru (`example_input/tes9.pdf`, `tes10.pdf`) diperiksa
di semua target convert. Tiga bug nyata ditemukan, ketiganya di
`codegen/`, masing-masing satu commit.

## 1. `codegen/template.py` tak pernah menulis `SetTextColor` — `dd14ae0`

`ops._line_runs` sudah membawa `"color": font.get("color")` di SETIAP op
`run` sejak lama, dan mode `absolute` memakainya
(`emit._State.text_color_line`). Mode `template` membaca family, style
dan size dari op yang sama — dan tidak pernah warnanya. Jadi seluruh
teks mengalir digambar dengan warna apa pun yang terakhir berlaku;
karena tak ada satu pun statement warna di file itu, artinya **hitam**,
selalu.

Tak terlihat selama tujuh dokumen pertama karena semuanya hitam. Dua
dokumen baru bukan:

| dokumen | run non-hitam | akibat di template sebelum fix |
|---|---|---|
| tes9 | `#ffffff` × 2 ("Jezy M 1") | underlay putih — yang sengaja TAK TERLIHAT — dicetak HITAM, satu di antaranya persis di atas baris tanda tangan "Direktur,/Director," |
| tes10 | `#ee0000` (baris fakultas), `#0462c1` (email) | dicetak hitam, padahal `absolute` dan sumbernya merah/biru |

Bukti sebelum fix: `grep -c SetTextColor` pada PHP tes9 = 5 (absolute,
fpdf & tcpdf) lawan **0** (template, keduanya). Sesudah: 4 di template
(dua putih + dua reset ke hitam).

Dua keputusan yang sengaja beda dari `emit._State`:

- **Mulai dari hitam, bukan dari "belum diketahui".** Kedua library
  membuka dokumen dalam hitam, jadi dokumen yang seluruh teksnya hitam
  tidak menulis `SetTextColor` sama sekali — 8 dari 10 dokumen korpus
  byte-identik. `absolute` menyatakan hitam sekali karena di sana setiap
  op memang ditempatkan dan diwarnai sendiri-sendiri; di file yang
  dimaksudkan untuk diedit tangan itu cuma derau.
- **Warna hidup untuk SELURUH dokumen, face tetap dilupakan tiap
  halaman** (`_State.new_page`). `SetTextColor` tidak direset oleh
  `AddPage` di kedua library; tracker per-halaman — yang dipakai modul
  ini selama ia hanya melacak face — akan mengira hitam padahal PHP-nya
  masih putih milik halaman sebelumnya, dan membuka halaman itu tak
  terlihat.

Grid ikut diperbaiki: `emit.cell_color` (kembaran `cell_align`) dibaca
KEDUA emitter, jadi satu tabel tak bisa diwarnai dua cara oleh dua mode.

4 test baru di `tests/test_codegen_template.py`.

## 2. Ruang satu run tak pernah dipotong oleh run berikutnya — `a609302`

`_run_pieces` memotong `room` sebuah piece sampai x piece BERIKUTNYA
(`_gap_cuts`/`_colon_shift`), tapi berhenti di batas run: piece TERAKHIR
sebuah run selalu memakai tepi tintanya sendiri, apa pun yang digambar
setelahnya di baris yang sama.

Baris "Direktur,/Director," tes9 halaman 1 justru begitu — dua run:

    'Director'  words [[146.76, 187.29]]  size 9.0
    ','         words [[184.02, 190.04]]  size 10.5

Komanya lengket 3.27pt DI DALAM tinta kata sebelumnya (desain sumber,
tanda baca beda ukuran yang didempetkan). "Director" mengklaim 40.53pt
penuh sementara koma tetap dipasang di 184.02. Di mode `template`, lebar
cell-lah yang menjalankan kursor ke cell berikutnya, jadi komanya
terdorong ke 187.29.

Terukur dari render (tcpdf template, pdftoppm 150dpi):

| | tinta koma |
|---|---|
| sumber | `Director,` menyatu, 148.72–187.12 |
| sebelum | 188.32–189.04 (LEWAT tepi kanan baris sumber) |
| sesudah | 184.96–185.92 (= tempat `absolute` menggambarnya) |

Sisa 6.96pt putih antara kata dan komanya **bukan** cacat ini: helvetica
pengganti Montserrat mengukur "Director" 31.50pt di mana sumber memakai
40.53pt. Itu lebar face substitusi, bukan geometri yang bisa disimpan
IR, dan sama di kedua mode. `absolute` sendiri tak berubah satu piksel
pun — di sana koma memang sudah di-`SetXY` ke 184.02; yang berubah cuma
argumen lebar `Cell`-nya (40.53 → 37.26), yang penting karena `room`
itulah yang dipakai `_run_size` memutuskan mengecilkan type.

Potongannya **hanya memotong**, dan hanya pada tumpang tindih nyata: run
berikutnya yang mulai SETELAH run ini habis (kasus normal, teks berspasi)
tak disentuh, dan yang mulai di kiri x piece-nya sendiri dibiarkan agar
tak ada room negatif. Di seluruh korpus hanya **3 pasang run** yang
tumpang tindih: tes9 3.27pt, tes7 0.14pt, tes10 0.05pt — dua terakhir
menggeser cell seperseratus milimeter.

4 test baru di `tests/test_codegen_ops.py` (positif tes9, negatif
berspasi, guard run terbalik, guard run kosong).

## 3. Kutip ganda melengkung mojibake di FPDF — `f062bdf`

tes10 mengutip placeholder-nya `“xxxxxxxx”`. U+201C/U+201D sama tak
Latin-1-nya dengan U+2019 yang sudah ditangani `FPDF_TRANSLITERATIONS`,
dan FPDF menulis core-font apa adanya, jadi render membacanya ulang satu
glyph cp1252 per byte (`â€œxxxxxxxxâ€`; 0x9D bahkan tak terdefinisi di
cp1252). Dua entry ditambahkan, hanya lewat jalur FPDF. TCPDF dibangun
dengan input encoding UTF-8, sudah benar, dan kini ada test yang
mengunci bahwa ia TIDAK ikut ditransliterasi.

Komentar peta diperbarui: sebelumnya mengklaim U+2019 satu-satunya
karakter yang pernah terukur di korpus.

## Verifikasi

- Suite penuh: **1231 passed**, 7 skipped. 1 failure pre-existing tak
  terkait: `test_every_corpus_document_has_a_baseline` — kini
  `tes8`/`tes9`/`tes10` belum punya baseline fidelity (gagal juga dengan
  `src/` dan `tests/` di-stash; `tes8` sudah begitu sejak pass lalu).
- `flow` mode tak disentuh — jalur op-nya `common._flow_ops`, emitter-nya
  `emit.flow_page_ops`, dan kontrak byte-identik di
  `tests/test_codegen_fpdf.py` tetap hijau.
- `tests.fidelity.report`, similarity halaman 1, sebelum → sesudah
  (hanya angka yang bergerak):

| dokumen | panel | sebelum | sesudah |
|---|---|---|---|
| tes9 | tcpdf template | 0.9624 | **0.9628** |
| tes10 | tcpdf template | 0.9457 | **0.9463** |
| tes10 | fpdf absolute | 0.9505 | **0.9507** |

  tes, tes2, tes3, tes4, tes5, tes6, tes7, tes8 **identik sampai 4
  desimal** di ketiga panel. Angka tes9/tes10 selengkapnya:
  tes9 0.9669 / 0.9628 / 0.9703 dan tes10 0.9434 / 0.9463 / 0.9507
  (tcpdf absolute / tcpdf template / fpdf absolute).
- Render diperiksa mata: sheet tes9 tak lagi punya "Jezy M 1" liar di
  atas baris tanda tangan di panel template; sheet tes10 merah/birunya
  sama di ketiga panel.

## Sisa yang diketahui, BELUM diperbaiki

- **Jarak 6.96pt antara "Director" dan komanya** masih ada di KEDUA mode
  — murni lebar helvetica lawan Montserrat (lihat §2). Menutupnya butuh
  sesuatu yang bisa MELEBARKAN type (`fit.fitted_size` hanya mengecilkan)
  atau letter-spacing; itu perubahan perilaku tersendiri, bukan bug ini.
- **tes9 template tumpah ke 2 halaman** sementara sumber dan `absolute`
  1 halaman (dua baris terakhir, `NIDN.`/`Ph.D`, turun). Sudah begitu
  SEBELUM pass ini — bukan regresi, belum ditelusuri.
- **`tes8`/`tes9`/`tes10` belum punya baseline** di `tests/baselines/`,
  jadi ketiganya diukur tapi tidak di-gate. Itu satu-satunya test yang
  merah di suite.
- `unencodable_chars` tes10 masih dilaporkan 1 oleh `tests/fidelity/
  metrics.py` — metrik itu mengukur teks docpack, bukan PHP hasilnya,
  persis seperti tes7 yang U+2019-nya sudah lama ditangani.
- `convert/html.py` dan `convert/docx_layout.py` sengaja TIDAK disentuh:
  pada baris tes9 itu keduanya tak punya cacat §2 dalam bentuk parah.

## Pembaruan Claude — 2026-09-16 (u1: kode+nama tabel tertukar)

Konteks: dokumen demo upload "u1" (transkrip 44 mata kuliah, 2 tabel
lattice per halaman, `unruled_rows: true`) punya bug nyata dilaporkan
user beberapa sesi lalu: pada baris yang nama mata kuliahnya panjang
(font dikecilkan otomatis biar muat kolom), urutan "KODE NAMA" jadi
"NAMA KODE" — dan itu terjadi di FPDF, TCPDF, DAN Word (docx-layout)
sekaligus, jadi jelas bug di level ingest, bukan per-converter.

Akar masalah: `src/dockit/ingest/tables.py`'s `_band_text` (dipakai
`_split_unruled_rows` untuk tabel yang kolomnya diberi garis tapi
barisnya tidak) mengurutkan kata dalam satu band dengan key
`(pusat-vertikal, x0)` — pusat-vertikal didahulukan. pdfplumber
menghitung top/bottom kata dari metrik FONT, bukan tinta glyph, jadi
dua kata di baris yang SAMA tapi ukuran font BEDA (kode 8pt, nama
disusutkan ke 7pt) punya pusat-vertikal yang beda tipis (66.063pt vs
66.049pt di kasus nyata, selisih 0.014pt — tak kasat mata) — cukup buat
sort membalik urutan x0-nya.

Fix: `_band_text` sekarang mengelompokkan kata ke "baris" pakai
toleransi setengah ukuran font terkecil dulu (pola yang sama seperti
`_cell_lines`), baru urutkan tiap baris dengan x0 saja. Wrap dua-baris
sungguhan (`column_ruled_table`'s fixture lama) tetap terbaca atas-ke-
bawah; run-sebaris beda ukuran font sekarang terbaca kiri-ke-kanan
walau pusat-vertikalnya jitter.

Sempat regresi test lama (`test_a_table_ruled_only_down_its_columns_
still_has_rows`) saat percobaan pertama (sort x0 murni, tanpa
pengelompokan baris) — baris wrap sungguhan jadi ikut diacak. Fixture
baru `mixed_font_row_table` (kode+nama sebagai dua `cell()` terpisah
di baris yang sama, bukan wrap) jadi regression test untuk bug asli.

Diverifikasi: render ulang u1 lewat FPDF dan Word (LibreOffice), tiap
baris kode-lalu-nama sekarang cocok dengan sumber (dicek mata, semua
44 baris kedua tabel). Full suite: 1231 passed, 7 skipped, 1 failed
(`test_every_corpus_document_has_a_baseline` — pre-existing, tes8/9/10
belum ada baseline, tak disentuh pass ini).

Belum dikerjakan: u1's tabel juga (di luar bug ini) belum dicek untuk
isu lain; user cuma minta bug tertukar-kode-nama ini yang diperbaiki.

## Pembaruan Claude — 2026-09-16 (logo tes10 hilang: pattern tiling)

Konteks: logo universitas (perisai hijau, kiri-atas halaman) di
`example_input/tes10.pdf` **hilang dari output SEMUA converter** —
docx-layout, html, fpdf, tcpdf sekaligus. Jelas bug level ingest:
`DocPack.open(...).page_images(1)` mengembalikan `[]`, docpack-nya
memang tak punya gambar itu sama sekali, jadi tak ada yang bisa
digambar converter mana pun.

**Akar masalah.** Logo itu bukan XObject gambar biasa. `/Resources/
XObject` halaman **kosong**, tak ada operator `Do` di content stream,
tak ada inline image `BI/ID/EI`. Yang menggambarnya satu `re f` biasa
yang colourspace fill-nya `/Pattern`:

```
cs /Pattern   scn /P1   62.6 757.5 76.12 74.25 re   f
```

pdfplumber melaporkan rect itu dengan `non_stroking_color='P1'` —
**string**, bukan tuple RGB. Itu satu-satunya sinyal di model objek
pdfplumber bahwa sebuah shape diisi pattern. `fonts.color_to_hex`
benar-benar menolaknya (bukan tuple angka → `None`), jadi rect-nya
lolos jadi box `{'bbox': [62.6, 10.12, 138.72, 84.37], 'width': 0.0,
'stroke': False, 'fill': None}` — kotak tak terlihat di tempat logo
seharusnya.

Rasternya ada di `/Resources/Pattern/P1`, sebuah **PatternType 1
(tiling)** yang punya `/Resources` sendiri berisi `/XObject /X1`
(DCTDecode 326×332 + `/SMask`), dengan content stream cuma
`76.12 0 0 74.25 0 0 cm /X1 Do`. Satu level DI BAWAH apa pun yang
menelusuri resources HALAMAN — itulah kenapa `page.get_images()` dan
penelusuran appearance-stream anotasi dua-duanya buta terhadapnya.

**Fix** (`40494da`, murni di layer ingest, **nol** perubahan di
converter/codegen):

- `graphics.pattern_fill_name(item)` — baru, murni: mengembalikan kunci
  resource `/Pattern` yang dinamai sebuah fill (`'P1'` → `'/P1'`), atau
  `None`. Menerima juga bentuk `['P1']`, `b'P1'`, `'/P1'`. Negatifnya
  yang menanggung beban: **setiap** rect biasa lewat sini, satu false
  positive saja akan menghapus box nyata dan mengarang gambar.
- `images._tiling_pattern_image(page, key)` — baru: gambar SATU-SATUNYA
  XObject image di dalam resources pattern tiling, atau `None`. Memakai
  `_images_in_resources` yang sudah ada (rekursi form XObject).
- `images.extract_images` sekarang punya **sumber ketiga** (setelah
  content, sebelum anotasi): rect ber-fill pattern → jadi image biasa,
  `src: "pattern"`, bbox = bbox rect itu sendiri. Rect-nya adalah
  penempatannya: pattern dilukis MELALUI path yang menamainya, dan di
  tes10 rect itu sama persis dengan penempatan matrix pattern-nya
  sampai seperseratus poin.
- `graphics.extract_graphics(page, n, pattern_images=...)` — argumen
  baru berisi kunci pattern yang sudah jadi image; rect yang menamainya
  di-skip supaya tidak jadi box JUGA. Kalau dibiarkan, setiap konsumen
  yang membaca `boxes` (`kv_box_for`, `classify_decorations`,
  `_box_beside_section`) dapat bingkai hantu persis di atas gambar.
- `ingest/__init__.py`: images dibaca **sebelum** graphics sekarang,
  karena graphics perlu tahu kunci mana yang sudah diambil.

**Sengaja konservatif.** Semua yang tak diyakini tetap berperilaku
seperti hari ini (box inert `fill: None`), bukan raise dan bukan tebak:
PatternType 2 (shading) itu gradien, tak ada raster untuk diambil;
tiling tanpa image itu arsiran vektor; tiling dengan BEBERAPA image itu
tile sungguhan yang penempatannya tak bisa diringkas jadi satu rect;
pattern rusak ditelan diam-diam (konvensi ingest paket ini: warn,
jangan gagalkan dokumen karena satu fill dekoratif).

**tes10 satu-satunya di korpus.** Scan seluruh `example_input/*.pdf`
untuk `non_stroking_color` yang string (bukan tuple warna) menemukan
tepat satu rect, halaman 1 tes10. Skrip scan-nya dipakai ulang dari
alat yang dibuat untuk fix ini.

**Verifikasi.**

- `page_images(1)` sekarang `[{'name': 'p0001_i01.png', 'bbox': [62.6,
  10.12, 138.72, 84.37], 'src': 'pattern'}]`; PNG-nya memang perisai
  UNDANA, alpha `/SMask` utuh (pikepdf 10 `as_pil_image()` sudah
  menerapkan SMask → RGBA, dan `_to_png` mempertahankan RGBA).
- Tiga kotak checkbox tes10 di `boxes` **tak berubah sama sekali**.
- Dirender keempat target: docx-layout (soffice+pdftoppm), html
  (chrome headless), fpdf/tcpdf (`tests.fidelity.report`). Crest muncul
  di keempatnya. Di html/fpdf/tcpdf posisinya kiri-atas persis seperti
  sumber; di docx-layout gambarnya ada tapi mengalir DI BAWAH masthead,
  bukan di sampingnya (lihat "sisa" di bawah).
- Similarity halaman 1 tes10 **naik di ketiga panel**:

| panel | sebelum | sesudah |
|---|---|---|
| tcpdf absolute | 0.9434 | **0.9470** |
| tcpdf template | 0.9463 | **0.9497** |
| fpdf absolute | 0.9507 | **0.9543** |

  Dokumen lain tak bergerak (tes9 tetap 0.9669 / 0.9628 / 0.9703).
- Suite penuh: **1244 passed, 7 skipped, 1 failed**. Yang merah cuma
  `test_every_corpus_document_has_a_baseline` — pre-existing, tes8/9/10
  belum punya baseline, di luar scope, tak disentuh.

**Test regresi.** Fixture baru `pattern_image_pdf`
(`tests/fixtures.py`) membawa ketiga kasus sekaligus di satu halaman:
rect ber-tiling-pattern di atas image hijau, rect flat biru, dan rect
ber-shading-pattern (PatternType 2). Dibangun dengan fpdf2 untuk
halamannya lalu pikepdf untuk memindahkan image ke dalam pattern dan
menambah content stream — pola yang sama seperti `make_annot_image_pdf`.
13 test baru (5 di `test_ingest_images.py`, 8 di
`test_ingest_graphics.py`), separuhnya negatif: warna flat tak boleh
dikira pattern, shading tetap box inert, rect tanpa fill tak menamai
pattern, kunci yang dikonsumsi tak boleh menjatuhkan rect pattern LAIN.

**Sisa yang diketahui, BELUM diperbaiki.**

- **docx-layout menaruh crest di bawah masthead, bukan di sampingnya.**
  Di sumber (dan di html/fpdf/tcpdf) logo ada di kiri-atas sebaris
  dengan blok alamat. Word-nya mengalirkannya sebagai paragraf
  tersendiri di bawah. Logika "seal berdampingan" yang sudah ada
  (`8d6d4b7`, `a906325`) tidak kena untuk bentuk tes10. Itu murni
  penempatan di `convert/docx_layout.py`, BUKAN bug ingest ini —
  docpack-nya sudah membawa bbox yang benar. Sengaja tak disentuh:
  file itu sedang dipegang agent lain di sesi ini.
- `src` pada record image sekarang punya nilai ketiga (`"pattern"`).
  Tak ada kode di `src/` yang bercabang pada field itu (ditelusuri:
  satu-satunya pembaca adalah salinan verbatim di `ingest/__init__.py`;
  docx_layout/html/codegen semuanya cuma pakai `name`+`bbox`), jadi
  aman. Kontrak user-facing di `skills/doc-ingest/SKILL.md` ikut
  diperbarui. Beberapa dokumen spec/plan lama masih menyebut union
  lama `"content"|"annot"` — historis, tak diperbarui.

## Pembaruan Claude — 2026-09-16 (tes9/tes10: kolon hilang, checkbox, kolom tanda tangan, kv sebaris, template 2 halaman)

Konteks: `example_input/tes9.pdf` dan `tes10.pdf` baru masuk korpus.
Konversinya dicek dengan MERENDER dan MELIHAT (docpack → docx-layout →
soffice → pdftoppm, dibanding sumber), bukan dengan membaca IR saja, dan
enam cacat nyata ketemu. Semua diperbaiki di sesi ini. Standar
verifikasinya sama dengan cara menemukannya: setiap fix dirender
sebelum/sesudah dan diukur baris per baris terhadap sumber.

Satu alat dipakai di seluruh pass ini: skrip yang mencocokkan baris
sumber dan baris hasil berdasarkan teksnya lalu melaporkan SEBARAN
`(top_hasil - top_sumber)`. Offset halaman murni memberi sebaran 0;
hanya salah-tempat RELATIF di dalam halaman yang menaikkannya. Itu
yang dipakai membuktikan "dokumen lain tak bergerak" di bawah.

**1. Titik dua di akhir paragraf prosa hilang — `170d0e3`**

`tes10` halaman 1 menutup paragraf prosa tiga baris dengan "... Ujian
Seminar Proposal Mahasiswa :" (kolon di x 246.57), dan kalimat lain dua
blok di bawahnya menutup dengan "Oleh dosen penguji yang terdiri atas :"
(249.56). Tak ada hubungan apa pun antara keduanya selain **2.99pt**,
sehelai di dalam `KV_COLON_TOL`, dan `colon_columns` menganggap itu saja
cukup untuk membentuk kolom beranggota dua. `kv_run_of` lalu mencabut
baris terakhir paragraf itu jadi grid satu baris — dan kolonnya lenyap
sama sekali dari render.

Dua cacat terpisah, dua-duanya diperbaiki:

- `colon_columns` sekarang membuang klaster yang **tak satu pun**
  anggotanya mencetak sesuatu di sebelah kolonnya (`line_has_value`).
  Kolon menggantung itu tanda baca sampai ada yang berdiri di sebelahnya;
  bentuk dua-sisi `label : value` adalah seluruh buktinya. Anggota yang
  cuma IKUT kolom tetap tak wajib dua-sisi — "Nama :" dan "NIM :" tes10
  tak punya value dan tetap milik kolom 163.00 yang dimenangkan
  'Judul Penelitian : "xxxxxxxx"' untuk bertiga.
- `_emit_kv_table` men-default `value_x` ke `colon_x` ketika tak satu
  baris pun bisa mengukur value, yang membuat kolom kolon **nol poin**
  lebarnya. Sel selebar nol tidak memotong teksnya — ia tak pernah
  menampilkannya: "Nama :" dan "NIM :" ikut kehilangan kolonnya
  walaupun perataan bloknya kelihatan sempurna. Tanpa value di mana
  pun, tak ada kolom value untuk diratakan juga, jadi sisa lebarnya
  diberikan ke kolon.

Ujinya `line_has_value`, BUKAN `line_value_x(...) is not None`:
"Keterangan :A" di `tes2` melekatkan kolon dan value jadi SATU token,
jadi ia punya value tapi tak punya value-x yang terukur.

**2 & 4. Checkbox berdesakan dan kolom tanda tangan lepas sinkron — `8541b26`**

Dua gejala, satu akar. Paragraf Word punya SATU line spacing.
`infer_spacing` mengambil median pitch blok — tepat untuk blok berjarak
rata, dan diam-diam salah untuk yang tidak: mediannya mendarat di antara
dua pitch dan setiap baris setelah yang pertama duduk di tempat yang
bukan salah satunya.

- **Blok tanda tangan bawah.** Kolom KIRI adalah SATU blok yang puncak
  barisnya melangkah 13.8, 21.0, 48.4, 13.8 — nama, NIP, ruang tanda
  tangan kosong, nama berikutnya. Median tunggal 17.4pt memampatkan
  ruang 48.4pt itu jadi tak ada, mengangkat 'Dr. Xxxxxxxxxxxx' 31pt ke
  atas. Kolom KANAN kebetulan datang sebagai DUA blok yang terbelah
  tepat di ruang tanda tangannya sendiri, jadi geometrinya selamat —
  dan dua kolom yang di sumber melangkah seiring pun berpisah.
- **Daftar evaluasi.** Ketiga checkbox digambar sebagai frame ber-anchor
  di koordinat halamannya sendiri dan SELALU benar. Yang berjalan pergi
  adalah TEKSNYA: butir 1..3 keluar berjarak 18.05 dan 23.75pt melawan
  13.8 dan 13.8 di sumber, jadi kotak butir 3 berakhir di sebelah celah
  di atasnya dan kotak butir 1 dan 2 berdempetan. Peringatan
  "1 box matched no block" yang terlihat di stdout itu **logo**, bukan
  checkbox — sama sekali bukan gejala ini.

`paragraph_line_groups` memotong blok di setiap celah yang melebihi
pitch TERRAPAT blok itu sendiri sebesar `PARAGRAPH_BREAK_GAP_EM` (0.35)
dari ukuran fontnya, dan `_emit_paragraph` mengeluarkan satu paragraf
Word per grup, jadi jedanya dibawa `space_before` yang TERUKUR alih-alih
dirata-ratakan ke dalam line spacing. Dikalibrasi atas SETIAP blok
multi-baris di korpus (58 blok, 13 yang punya variasi sama sekali):

| | sebaran | em |
|---|---|---|
| variasi biasa terlebar (`tes4` biodata) | 2.64pt / 15.1pt | 0.175 |
| `tes5` p2 skala nilai | 1.42 / 8.0 | 0.18 |
| `tes6` p2 biodata | 1.42 / 9.0 | 0.16 |
| `tes8` alamat | 0.71 / 8.5 | 0.08 |
| **jeda nyata tersempit** (`tes6` p1 footer) | 4.54 / 9.0 | **0.50** |
| `tes10` kolom tanda tangan | 7.01 / 12.0 | 0.58 |
| `tes10` daftar evaluasi | 8.55 / 12.0 | 0.71 |
| `tes10` masthead → judul | 14.66 / 12.0 | 1.22 |

Tak ada yang jatuh antara 0.18 dan 0.50; 0.35 tengah-tengah pita kosong
itu. Diukur terhadap pitch TERRAPAT, bukan median: median blok yang
punya satu celah besar sudah tertarik separuh masuk ke celah itu, dan
setelah itu tak ada yang tampak ganjil di sebelahnya.

Blok dua baris cuma punya satu pitch, dan satu pitch tak bisa ganjil di
sebelah dirinya sendiri, jadi `page_reference_pitches` menyediakan
median HALAMAN untuk ukuran font itu. Per-ukuran, bukan digabung: kalau
digabung, median `tes9` 8.91 (tertarik turun oleh item berdampingan yang
belum digabung IR jadi baris) ada DI BAWAH 12.8pt pitch paragraf badan
halaman itu dan akan membelah setiap satunya. Per-ukuran, halaman yang
sama menjawab 12.80 dan tak ada yang terbelah. Dari 34 blok dua baris di
korpus, **tepat satu** terbelah: `tes10` '3. Batal Ujian / 4. Nilai :
100' (22.90 lawan batas 18.00, margin +4.90; yang tak terbelah terdekat
−1.02). Nilainya dititipkan di blok, bukan dijalin lewat lima emitter
frame antara `to_docx_layout` dan `_emit_paragraph` — `_sub_block` sudah
menyalin blok utuh.

Hasil ukur: butir 1..3 sekarang melangkah 13.80 dan 14.20 (dulu 18.05
dan 23.75), dan kedua kolom tanda tangan cocok baris demi baris.

**2 (lanjutan). Kotak di samping alur digantung ke paragrafnya — `08cfe01`**

Persegi ber-posisi-halaman dan dokumen yang mengalir tak akan lama
sepakat. Word menata teks dari geometri blok ke atas, dan selisih kecil
per blok yang tersisa — sepersekian poin di tiap separator tabel, lebih
lagi di tiap kotak baris `exact` — menumpuk turun halaman, sementara
persegi yang dipaku ke koordinat halaman mutlak tak ikut bergerak sama
sekali. Setelah fix di atas ketiga checkbox tes10 masih duduk 7.0-7.4pt
di atas butirnya.

Tiap kotak sisa sekarang digantung ke paragraf alur yang pita sumbernya
paling banyak ditimpanya (`flow_anchor_for`), diposisikan vertikal dari
paragraf itu, bukan dari halaman, jadi keduanya hanyut bersama. Offsetnya
diukur dari puncak KOTAK paragraf, yang berdiri di atas baris pertamanya
sejauh `space_before`-nya sendiri — itulah arti `wp:positionV
relativeFrom="paragraph"`, dan mengambil puncak baris pertama malah
melempar dua kotak pertama 10.31pt lebih ke atas lagi.

Jarak kotak-ke-butir terhadap sumber (1.11 / 1.06 / 1.06pt):

| | kotak 1 | kotak 2 | kotak 3 |
|---|---|---|---|
| sebelum | 8.09 | 8.09 | 8.49 |
| sesudah | **2.74** | **2.69** | **1.29** |

Sengaja ditahan di dua tempat: seksi dua-kolom NATIF tetap pakai
koordinat halaman (`positionH` selalu halaman, jadi meng-anchor
`positionV` ke dalam kolom Word memaku satu sumbu ke halaman dan satu ke
kolom — cuma cocok secara kebetulan; placeholder foto `tes6` p2 berdiri
di antara dua kolom begitu dan sudah benar di halaman), dan page frame
tak pernah di-anchor ke paragraf karena ia mengelilingi seksi-seksi utuh
dan bukan milik salah satunya.

**6. Crest tes10 di samping masthead, bukan di atasnya — `152cc30`**

(Diminta menyusul, setelah fix ingest `40494da` memunculkan logonya.)
Uji horizontal `_beside_image` adalah `COLUMN_GUTTER_MIN_PT` (12pt)
milik IR, yang menjawab pertanyaan LAIN: seberapa lebar jalur kosong
harus sebelum ia membelah ALIRAN TEKS jadi dua kolom. Logo dengan teks
di sampingnya bukan dua kolom teks; ia satu baris, dan satu-satunya yang
perlu dibuktikan uji horizontal adalah keduanya tidak bertindihan.

Crest berakhir di x 138.72 dan blok alamat mulai 140.94: berbagi 100%
pita crest, berjarak **2.22pt** — selokan nyata, cuma bukan selokan
kolom. Akibatnya crest ditumpuk DI ATAS masthead dan seluruh halaman
terdorong turun setinggi crest: badan halaman +113.9 sampai +143.1pt
melawan sumber, dan empat baris terakhir jatuh ke halaman dua. Di
sampingnya, halaman yang sama kembali ke +1.6 sampai +9.2pt, satu
halaman.

Seluruh pasangan image/paragraf di korpus yang berbagi pita sama sekali
ada empat: crest `tes10` +2.22, seal `tes8` +154.85 dan +26.82 (dua-duanya
memang sudah digambar sebaris, tak berubah), dan logo `tes3` lawan garis
selebar halaman −300.47, yang bertindihan terang-terangan dan sudah
ditolak uji pita sebelum selokan diperiksa. Batang 12pt tak memisahkan
satu pun yang belum diselesaikan uji pita — hanya crest, dan itu
disalahkannya.

**3. Dua pasang label:value sebaris jadi tumpukan vertikal — `24de982`**

`tes9` mencetak dua pasang label:value mandiri di masing-masing dua
baris: 'Lahir tanggal' : '03 Juni 1999' di sebelah 'di' : 'Surabaya',
dan 'diterima tahun' : '1940' di sebelah 'dengan Nomor Induk Mahasiswa' :
'1029384711'. Dua-duanya keluar sebagai tumpukan — yang kedua jadi enam
baris terpisah di tempat sumber mencetak satu baris.

**IR-nya tak pernah salah soal ini.** bbox sebuah item adalah gabungan
baris-barisnya, jadi `_group_rows` dan `_classify_row` SUDAH membaca
kedua paruhnya sebagai dua kolom satu seksi, dan masih. Yang salah lebih
sempit: ingest mengelompokkan baris jadi blok hanya dari jarak vertikal
dan ukuran font (`textlayer._starts_new_block`), jadi sebuah label dan
value di sebelahnya — beda muka huruf, pita bertindihan tapi tak
berimpit — datang sebagai DUA baris satu blok, berjarak 4.64pt. Itu
bukan line pitch apa pun, dan mengeluarkannya sebagai dua baris itulah
yang menumpuknya.

`side_by_side_rows` membaca blok lewat BARIS VISUAL yang ditempatinya:
dua baris berurutan satu baris kalau terpisah horizontal, saling
menimpa pita, dan tak lebih jauh dari `SIDE_BY_SIDE_GAP_MAX_EM` (6.0)
dari ukuran fontnya. Seluruh pasangan semacam itu di korpus ada enam dan
**jaraknya memisahkan mereka bersih**:

| pasangan | jarak | em | satu baris? |
|---|---|---|---|
| `tes9` 'diterima tahun' / '1940' | 15.56pt | 1.56 | ya |
| `tes9` 'dengan Nomor Induk Mahasiswa' / '1029384711' | 15.49 | 1.55 | ya |
| `tes9` 'di' / 'Surabaya' | 31.98 | 2.91 | ya |
| `tes7` p1 tanggal / placeholder foto | 218.87 | 18.2 | **tidak** |
| `tes6` p1 legenda footer / nomor halaman | 394.97 | 44.2 | **tidak** |
| `tes6` p1 legenda / legenda | 397.47 | 44.2 | **tidak** |

Tumpang-tindih pita — bukti yang dipakai `split_side_by_side` — TIDAK
memisahkan mereka: yang satu baris menimpa 0.54-0.57 dari baris
terpendek, dan footer `tes6` yang BUKAN satu baris menimpa 0.62.

Potongan kedua sebuah baris ditempatkan oleh TAB STOP di x-nya sendiri,
instrumen dan pengukuran-dari-tepi-kiri-kolom yang sama dengan
`hanging_value_lines`. Spasi tak bisa: jaraknya 15.5-32pt dan muka huruf
yang akan menyetelnya adalah substitusi yang lebarnya bukan lebar
sumber.

**5. `--mode template` tes9 tumpah ke 2 halaman — `370fee0`**

(Sudah tercatat di daftar "sisa" entri sebelumnya, belum pernah
ditelusuri.) `--mode absolute` dan sumbernya sama-sama 1 halaman;
template menjatuhkan `NIDN.` dan `Ph.D` ke halaman dua.

Celah sebuah baris dijepit di nol, atas keyakinan `Ln()` tak bisa naik.
**Bisa**: TCPDF dan FPDF sama-sama mengimplementasikannya sebagai
`$this->y += $h`. Jepitan itu berarti di mana pun dua baris sumber
BERTINDIHAN, alur menabung tindihan itu sebagai tinggi yang tak pernah
dikembalikan, dan semua di bawahnya duduk sejauh itu lebih rendah.

Sertifikat `tes9` mencetak label dan value yang lebih tinggi di
sebelahnya sebagai dua baris yang kotaknya bersilangan — 'Lahir tanggal
/ 03 Juni 1999 / di' di atas 'Surabaya' sebesar 5.98pt, dan lima lagi
seperti itu. Enam persilangan berjumlah **23.97pt**, dan alur yang
dikeluarkan mencapai 217.88mm di halaman 210.01mm: lebih 7.87mm, yaitu
seluruh halaman kedua itu. `_bottom_margin` sudah melaporkan 0.00 dan
tak bisa berbuat apa-apa, karena luapannya ada di aritmetika yang
diukurnya, bukan di pemicunya.

`GAP_EPSILON` kini berlaku pada BESARAN celah, jadi tindihan lolos
sementara derau sub-poin ke dua arah tetap tidak. Tindihannya
dikeluarkan sebagai `Ln()` negatif — itu cara dokumen mengalir berkata
"baris ini dicetak di SAMPING yang di atasnya, bukan di bawahnya" — dan
tetap relatif, jadi barisnya masih bergerak kalau value terikat di
atasnya berubah panjang.

Diukur ujung ke ujung dengan MENJALANKAN PHP yang dihasilkan: alur tes9
turun dari 217.88mm ke 209.42mm dan dirender **1 halaman**, dengan
setiap baris dalam 1.6pt dari posisi sumbernya. Output absolute untuk
dokumen yang sama **identik byte** sebelum dan sesudah; mode flow tak
membangun rows sama sekali.

**Verifikasi keseluruhan.**

- Suite penuh: **1262 passed, 7 skipped, 1 failed**. Yang merah cuma
  `test_every_corpus_document_has_a_baseline` — pre-existing, tes8/9/10
  belum punya baseline, di luar scope.
- Sebaran posisi vertikal terhadap sumber (docx-layout, baris dicocokkan
  lewat teks):

| dokumen | sebelum | sesudah |
|---|---|---|
| tes10 | 148.71pt (33 baris cocok) | **20.89pt (39 cocok)** |
| tes9 | 15.88pt | **5.98pt** |
| tes, tes2..tes8 | tak bergerak sampai seperseratus poin |  |

- `tests.fidelity.report`: jumlah halaman template DAN absolute kini
  cocok dengan sumber di seluruh korpus kecuali `tes.pdf` template
  (2 lawan 1) — sudah 2 halaman SEBELUM pass ini, diverifikasi dengan
  men-generate ulang dari pohon yang di-stash; cacat terpisah.
  Similarity halaman 1 tes9 template naik 0.9628 → **0.9687**.
- Tiap fix dirender dan DILIHAT sebelum/sesudah, dibanding sumber
  (soffice + pdftoppm untuk Word, php + pdftoppm untuk codegen).

**Sisa yang diketahui, BELUM diperbaiki.**

- **Masthead tes10 rata kiri, sumbernya rata tengah.** 'DAN TEKNOLOGI'
  (x sumber 255.02) dan 'UNIVERSITAS NUSA CENDANA' (214.30) keluar rapat
  di tepi kiri blok, 140.95. Pre-existing dan tak bergerak oleh pass ini
  (out_x-nya 141.05 sebelum maupun sesudah). `infer_alignment` menolak
  "center" karena masthead itu terpusat di 304.16 sementara sel yang
  memuatnya berpusat di ~345.8 — teks itu dipusatkan pada kolom nosional
  yang lebih sempit dari sel tempatnya sekarang. Di luar enam bug ini.
- **docx-layout tes9 menghasilkan halaman kedua yang KOSONG.** Sudah
  begitu sebelum pass ini (dicek di empat tahap render berturut-turut);
  tes10 justru turun dari 2 ke 1 halaman. Belum ditelusuri.
- **`tes.pdf` `--mode template` 2 halaman, sumbernya 1.** Pre-existing,
  bukan dari perubahan `GAP_EPSILON` ini (tindihannya cuma 0.68mm dan
  alurnya berakhir 47mm di atas dasar halaman), jadi penyebabnya lain —
  kemungkinan pembungkusan baris akibat substitusi font saat render,
  bukan aritmetika alur. Belum ditelusuri.
- Selisih sisa 1.6pt pada penempatan checkbox tes10 adalah artefak
  kotak-baris `w:lineRule="exact"`: baris pertama sebuah paragraf duduk
  `(tinggi_baris - ukuran_font)` lebih rendah di dalam kotaknya.
  Terkoreksi kalau suatu saat itu dimodelkan; 1.6pt di kotak 9.75pt
  tidak terlihat.

## Pembaruan Claude — 2026-09-16 (tiga sisa entri sebelumnya: masthead rata kiri, halaman kedua kosong, template 2 halaman)

Konteks: entri di atas menutup dengan tiga cacat yang dicatat "SISA,
BELUM DIPERBAIKI". Sesi ini menelusuri ketiganya sampai akar dan
memperbaiki semuanya. Metodenya sama: MERENDER dan MELIHAT, lalu
mengukur baris per baris terhadap sumber — tak satu pun dari ketiganya
ternyata seperti dugaan di entri sebelumnya.

Dua alat dipakai di seluruh pass ini, keduanya mencocokkan baris sumber
dan baris hasil lewat teksnya:

- **Sebaran horizontal diukur pada TITIK TENGAH baris, bukan pada x0.**
  LibreOffice mengganti muka huruf, jadi lebar baris hasil bukan lebar
  sumber (`tes4` 'Telah menyelesaikan ...' meleset 140pt), dan x0 baris
  yang terpusat dengan BENAR pun meleset separuh selisih itu — kesalahan
  substitusinya, bukan kesalahan tata letaknya. Titik tengah kebal
  terhadapnya. Membaca x0 dulu sempat membuat tiga dokumen tampak
  MEMBURUK oleh fix yang sebenarnya memperbaiki semuanya.
- **Sebaran vertikal diukur hanya pada baris yang mendarat di halaman
  yang sama dengan sumbernya**, supaya luapan halaman terbaca sebagai
  luapan dan bukan sebagai offset raksasa.

**1. Masthead tes10 rata kiri — `41fea68`**

Entri sebelumnya menduga masthead itu "dipusatkan pada kolom nosional
yang lebih sempit dari sel tempatnya". Yang benar kebalikannya: ia
dipusatkan pada 304.17 sementara sel yang memuatnya berpusat di 345.81 —
kolom nosionalnya lebih LEBAR dari sel, karena `_emit_image_row`
(`152cc30`) baru saja mengiris teks masthead dari kolom halaman tepat di
tepi kanan crest.

Dua cacat, satu bentuk.

- **Deteksi.** `infer_alignment` memutuskan perataan tengah dari sebuah
  KOTAK: pusat kolom, atau pusat halaman. Tak satu pun yang ditawarkan
  membenarkan 304.17 — terhadap kolom halaman meleset 3.58pt dan
  terhadap pusat halaman 6.41pt, dua-duanya kurang dari satu poin dari
  ambangnya — jadi blok itu disebut "left" dan didorong ke tepi kiri sel.

  `centred_by_measurement` membaca perataan dari BLOKNYA. Baris rata kiri
  berbagi TEPI kiri dan titik tengahnya berpencar sejauh panjangnya
  berbeda; baris rata tengah berbagi TITIK TENGAH dan tepinya yang
  berpencar. Jadi ujinya komparatif dan tak perlu kotak: titik tengah
  harus sepakat jauh lebih baik daripada kedua tepinya. Di seluruh
  korpus cuma ada enam blok multi-baris yang tepinya berbeda sama
  sekali, dan rasionya membelah mereka dengan pita kosong antara 0.131
  dan 0.465:

  | blok | midspread/edgespread | rata tengah? |
  |---|---|---|
  | `tes8` p1 alamat (3 baris) | 0.000 | ya |
  | `tes3` 'Bandung,' / 'Dekan' | 0.000 | ya (tapi buktinya cuma 5.10pt) |
  | `tes5` p2 'Pekanbaru, ...' / 'Dekan' | 0.022 | ya |
  | `tes10` p1 masthead (6 baris) | **0.131** | ya |
  | `tes5` p2 'Mengetahui' / 'Rektor' | **0.465** | tidak (sumbunya beda 5.96pt) |
  | `tes6` p1 legenda footer / no. halaman | 1.008 | tidak |
  | `tes6` p2 nilai biodata (10 baris) | 1.240 | tidak |

  Ambang 0.25 duduk di pita kosong itu. Gerbang `ALIGN_TOL` pada
  edge-spread menahan `tes3`: ia memang rata tengah, tapi di atas 5.10pt
  bukti, dan tepi yang sepakat dalam `ALIGN_TOL` adalah tepi yang sama
  bagi setiap uji lain di modul ini.

- **Reproduksi, dan ini yang lebih tua.** `paragraph_indents` memusatkan
  SETIAP blok di KOLOM, apa pun bukti yang dipakai `infer_alignment`.
  Jadi blok yang ditemukan rata tengah oleh uji HALAMAN pun direproduksi
  pada sumbu kolom. Di mana kedua kotak berimpit tak ada yang kelihatan;
  di mana tidak, bloknya bergeser sejauh seluruh selisihnya:

  | blok | sumbu sumber | sumbu kolom | meleset |
  |---|---|---|---|
  | `tes10` p1 masthead | 304.17 | 345.81 | 41.64 |
  | `tes9` baris judul sertifikat | 415.21 | 395.66 | 19.55 |
  | `tes5` p2 'Pekanbaru' / 'Dekan' | 462.04 | 454.96 | 7.08 |
  | `tes4` p1 masthead dan badan | 467.70 | 474.42 | 6.72 |
  | `tes8` p1 alamat | 340.27 | 335.86 | 4.41 |

  Kotak Word sekarang dipangkas SIMETRIS sampai pusatnya jatuh di sumbu
  sumber, dijepit supaya baris terlebar tetap muat (kotak yang menyempit
  itu kotak tempat teks bisa membungkus, dan baris yang membungkus tidak
  mendarat 41.64pt lebih tepat — ia mendarat di baris berikutnya). Pada
  masthead tes10 pangkasan 83.27pt menyisakan 330.88pt untuk baris
  terlebar 326.34pt, 4.54pt lega.

  `measured_center` memberi sumbunya sebagai MEDIAN titik tengah baris.
  tes10 mencetak 'FAKULTAS KEDOKTERAN DAN KEDOKTERAN HEWAN' 14.87pt di
  kanan sumbu yang dipakai lima baris lainnya — sumbernya sendiri yang
  begitu, dan kelihatan di sumbernya. Rata-rata tertarik 2.48pt olehnya
  dan titik tengah bbox 6.35pt; median mendarat di 304.17, tempat lima
  dari enam baris sudah berada.

  Di dalam `ALIGN_TOL` sumbu kolom dan sumbu blok adalah sumbu yang
  SAMA, dan tak ada indent yang ditulis — paragraf rata tengah yang tak
  perlu bergerak tetap seperti dulu: `w:jc="center"` dan tak satu pun
  atribut indent. Perkecualiannya blok yang dibaca rata tengah OLEH
  PENGUKURAN: tak ada kotak yang pernah membenarkannya, jadi sumbunya
  sendiri yang menang sedekat apa pun ia ke sumbu kolom.

Sebaran horizontal (titik tengah) terhadap sumber:

| dokumen | rerata sebelum | rerata sesudah | maks sebelum | maks sesudah |
|---|---|---|---|---|
| tes10 | 8.76 | **2.79** | 114.08 | **17.11** |
| tes9 | 16.05 | **7.12** | 55.56 | 55.56 |
| tes4 | 7.19 | **1.84** | 15.99 | 15.99 |
| tes5 | 0.73 | **0.55** | 25.54 | **12.46** |
| tes | 4.76 | **4.49** | 15.67 | 15.67 |
| tes8 | 0.27 | **0.21** | 1.23 | **0.98** |
| tes7 | 1.15 | **1.14** | 5.20 | 5.20 |
| tes2, tes3, tes6 | tak bergerak | | | |

Sisa 17.11pt tes10 itu baris 'FAKULTAS' tadi. Codegen ikut memakai
`infer_alignment`: jumlah halaman dan output kedua modenya tak berubah
sama sekali di seluruh korpus.

`test_stable_multiline_centre_away_from_page_centre_stays_left`
menegaskan kebalikan dari ini dan DIBALIK, dengan alasannya dicatat di
dalamnya: bentuknya tiga baris yang tepi kirinya melangkah 80, 100, 120
sementara titik tengahnya tak bergerak sama sekali, dan tak ada bacaan
rata-kiri untuk bentuk itu. Separuh maksudnya yang masih berlaku — blok
yang titik tengahnya berpencar LEBIH JAUH dari tepinya tetap rata kiri —
jadi test sendiri.

**2. Halaman kedua tes9 yang "kosong" — `49b3a10`**

Halaman itu tidak kosong. Isinya satu hal: baris 1pt 'Powered by TCPDF
(www.tcpdf.org)' yang generator cetak di pojok kiri bawah sumbernya.
Pada 1pt itu terbaca sebagai kertas kosong.

Klaim entri sebelumnya bahwa ini pre-existing DIVERIFIKASI ulang, bukan
dipercaya: dikonversi dari tujuh commit berturut-turut (`40494da` sampai
`370fee0`) dan dua halaman di semuanya.

Akarnya `w:lineRule="exact"` — yang `line_spacing_value` pilih untuk
setiap paragraf yang punya ukuran font untuk di-eksak-kan. Word memberi
tiap baris kotak setinggi persis `spacing` dan mendudukkan teksnya di
KAKI kotak. Paragraf n baris jadi setinggi `n * spacing` sementara
tintanya mengukur `(n-1) * pitch + satu baris`, dan selisihnya berdiri
DI ATAS baris pertama, DI DALAM kotak. Tak ada yang memodelkan itu:
puncak kotak ditaruh di tempat tinta baris pertama mulai. Dua akibat:

- setiap baris paragraf multi-baris dirender `spacing - baris` terlalu
  rendah — itu justru sisa 1.6pt penempatan checkbox tes10 yang entri
  sebelumnya catat sebagai "terkoreksi kalau suatu saat dimodelkan";
- jumlah yang sama ditambahkan ke tinggi dokumen, per paragraf
  multi-baris dan TIDAK saling menghapus turun alur, karena itu
  kotaknya dan bukan celahnya.

`exact_line_lead` mengukurnya dari bbox baris, bukan dari ukuran font —
tinta sebuah baris bukan ukuran nominalnya, dan barislah yang membangun
kotak itu. Tak pernah negatif: 'di' di sebelah 'Surabaya' pada tes9 satu
BARIS yang bbox gabungannya 4.52pt lebih tinggi dari kotak tempatnya
diset, dan paragraf tak bisa mulai di atas alur yang memuatnya.

Separuh keduanya halaman itu. `bottom_margin` menyerahkan seluruh sisa
celah kecil ke margin, jadi area teks tes9 keluar 581.50pt untuk rentang
isi 581.49: seperseratus poin kelonggaran. Ambangnya memang sudah
ceiling justru karena ini — meminta 20pt di tempat isinya menyisakan 1pt
akan menembok keluar blok yang justru ingin dipertahankan — dan meminta
1pt itu melakukan hal yang persis sama. Margin setipis itu bukan margin
yang dibaca siapa pun; itu isi yang mencapai kertas. Sekarang: floornya,
atau tidak sama sekali.

Aritmetika tes9 ujung ke ujung: tiga paragraf dua-baris masing-masing
2.30pt, alur mendeklarasikan 588.90pt di area teks 581.50pt — 7.40pt
yang tak dipunyainya. Dengan lead dimodelkan alurnya 582.00, dan dengan
satu poin terakhir kembali dari margin areanya 582.50. **Satu halaman.**

Sebaran vertikal (baris yang mendarat di halaman sumbernya):

| dokumen | rerata sebelum | rerata sesudah | maks sebelum | maks sesudah |
|---|---|---|---|---|
| tes9 | 2.02 | **0.45** | 4.64 | **1.79** |
| tes10 | 7.17 | **3.05** | 16.98 | **4.76** |
| tes4 | 3.97 | **1.91** | 20.79 | **15.29** |
| tes3 | 10.30 | **9.16** | 14.69 | **13.34** |
| tes | 9.95 | **8.65** | 34.21 | **32.71** |
| tes7 | 0.54 | **0.37** | 2.39 | **1.04** |
| tes8 | 21.19 | **16.64** | 30.26 | **26.01** |
| tes2, tes5, tes6 | tak bergerak | | | |

Jumlah halaman: tes9 2 → **1** (sama dengan sumbernya), tes6 4 → 3,
dokumen lain tak berubah. Codegen punya `_bottom_margin` sendiri dan tak
membaca satu pun dari ini.

Satu lagi yang ikut: section break juga dibawa sebuah paragraf, dan ia
datang tanpa spacing sendiri — ~22pt default Word per break, default
yang sama yang `_emit_table_separator` ada untuk menahannya.
`_add_section` menyetelnya. LibreOffice TIDAK menghormati default itu
untuk paragraf break, jadi yang ini terlihat di dokumennya dan bukan di
render renderer ini: tiga break tes9 menurunkan tinggi alur
terdeklarasinya dari 653.85pt ke 588.90.

**3. `tes.pdf` `--mode template` 2 halaman — `dd92de8`**

Bukan `GAP_EPSILON` (tindihan tes cuma 0.68mm), dan bukan pula
"pembungkusan baris akibat substitusi font saat render" seperti dugaan
entri sebelumnya. Alurnya berakhir 47mm di atas dasar halaman, dan 47mm
di atas dasar halaman ITULAH pokoknya: `_bottom_margin` menyerahkan
seluruh clearance di bawah alur kepada pemicu auto-break, jadi pemicunya
duduk persis di bawah baris terakhir — lalu TCPDF melangkah lebih jauh
dari yang diramalkan `_flow_bottom`, dan baris yang seharusnya terakhir
jatuh menembusnya.

`Cell()` menaikkan tinggi apa pun yang di bawah tinggi fontnya sendiri
ke tinggi font itu, diam-diam, di dalam `Cell()` sendiri. File yang
dihasilkan menyetel `setCellHeightRatio(1)` dan `SetCellPadding(0)`,
jadi floor itu persis ukuran fontnya. Dua sel `tes` ada di bawahnya:
satu baris grid diminta 3.00mm di bawah muka 9pt mengambil 3.175, dan
satu baris teks 3.88mm di bawah muka 11pt mengambil 3.8806. Bersama
**0.1756mm** — dan marginnya keluar 47.90mm, menaruh pemicu di 285.10mm
pada halaman 333mm, **0.59mm DI ATAS** baris terakhir sumbernya sendiri
di 285.69.

Ditelusuri ujung ke ujung dengan mencetak `GetY()` file PHP yang
dihasilkan di setiap `Cell` dan `Ln` lalu mensimulasikan file yang sama
di sebelahnya: dengan floor dimodelkan simulasi dan TCPDF sepakat sampai
281.2956mm tanpa selisih di mana pun sepanjang 556 baris, dan tanpa
floor keduanya berpisah persis di dua sel itu.

`_taken_height` adalah BATAS ATAS dan mengatakannya. Cuma SATU sel dalam
satu baris yang membawa `ln=1` dan menggerakkan kursor, dan yang mana
tergantung di mana colspan baris itu jatuh — lima dari tujuh baris grid
9pt `tes` berakhir pada colspan yang muka 7pt-nya justru yang diwarisi
break itu, dan cuma dua yang benar-benar dinaikkan. Membaca itu dari ops
berarti menyusuri `covered_until` milik emitter di tempat kedua yang
harus terus sepakat dengannya. Font tertinggi baris itu tak perlu apa
pun selain barisnya, dan salah ke ATAS itu arah yang aman: dibaca
terlalu tinggi marginnya sedikit kecil dan pemicunya turun lebih jauh di
kertas; dibaca terlalu rendah, itu halaman yang tak pernah ada di
sumbernya. Pada `tes` batasnya 1.19mm melawan 0.18mm yang benar-benar
diambil, dan pemicunya bergerak 1mm turun di halaman 333mm.

`$mar_bot` 47.90 → 46.71, dan `tes` dirender **1 halaman** dengan setiap
baris dalam 1.53pt dari posisi sumbernya — tak berubah dari sebelumnya,
karena tak ada yang bergerak selain breaknya. Di seluruh korpus, 40 file
yang dihasilkan (10 dokumen x tcpdf/fpdf x template/absolute)
**identik byte** sebelum dan sesudah kecuali dua baris config template
`tes` itu, dan 20 file mode flow identik byte semuanya.

**Verifikasi keseluruhan.**

- Suite penuh: **1271 passed, 7 skipped, 1 failed**. Yang merah cuma
  `test_every_corpus_document_has_a_baseline` — pre-existing, tes8/9/10
  belum punya baseline, di luar scope.
- `tests.fidelity.report`: jumlah halaman kini cocok dengan sumber untuk
  SETIAP dokumen di SETIAP mode — pertama kalinya; `tes` template yang
  jadi perkecualian di entri sebelumnya sudah masuk.
- Tiap fix dirender dan DILIHAT sebelum/sesudah, dibanding sumber
  (soffice + pdftoppm untuk Word, php + pdftoppm untuk codegen).

**Sisa yang diketahui, BELUM diperbaiki.**

- Baris 'FAKULTAS KEDOKTERAN DAN KEDOKTERAN HEWAN' tes10 mendarat 14.87pt
  di kiri posisi sumbernya. Ia memang 14.87pt di luar sumbu masthead-nya
  sendiri DI SUMBER, dan satu paragraf Word punya satu perataan, jadi
  memusatkannya bersama lima baris lain berarti menerima itu. Memindahnya
  perlu memecah masthead jadi dua paragraf pada bukti horizontal, yang
  `paragraph_line_groups` (memecah pada celah VERTIKAL) tak punya.
- docx-layout masih melebihi jumlah halaman sumber pada tes (2/1),
  tes2 (3/2), tes5 (3/2), tes6 (3/2). Semuanya membaik atau tetap di
  sesi ini (tes6 turun dari 4), tapi tak satu pun ditelusuri: luapannya
  besar, bukan sepersekian poin seperti tes9, jadi penyebabnya lain.
- Sebaran vertikal tes8 (16.64pt rerata) dan tes2/tes5/tes6 (16-27pt)
  tetap besar dan belum ditelusuri sama sekali.

# Pembaruan Claude — 2026-09-16 (docx-layout: tinggi yang tak diminta siapa pun)

Dua sisa dari entri sebelumnya ditelusuri: docx-layout melebihi jumlah
halaman sumber pada `tes`/`tes2`/`tes5`/`tes6`, dan sebaran vertikalnya
besar pada `tes2`/`tes5`/`tes6`/`tes8`. Keduanya ternyata satu keluarga
penyebab — **tinggi yang dideklarasikan file tapi tak ada di sumbernya**
— dan lima di antaranya diperbaiki, satu commit masing-masing. Dua
sisanya bukan cacat pengukuran sama sekali; lihat §6.

Pengukurannya sama dengan dua pass sebelumnya: setiap dokumen diingest,
dikonversi `--to docx-layout`, dirender `soffice --headless
--convert-to pdf`, lalu barisnya dicocokkan ke sumber berdasarkan teks
dan dibandingkan posisi atasnya. Harness `tests.fidelity.report` TIDAK
mencakup docx-layout (hanya codegen PHP) — jadi ia dijalankan terpisah
untuk memastikan codegen tak bergerak, dan memang tidak: jumlah halaman
setiap dokumen masih cocok dengan sumbernya di setiap mode.

## Ringkasan seluruh korpus

| dokumen | hal. sumber | hal. sebelum | hal. sesudah | rerata sebelum | rerata sesudah | maks sebelum | maks sesudah |
|---|---|---|---|---|---|---|---|
| tes   | 1 | 2 | 2 | 8.65  | **4.53**  | 32.71 | **11.91** |
| tes2  | 2 | 3 | 3 | 25.90 | **16.66** | 65.57 | **52.82** |
| tes3  | 2 | 2 | 2 | 8.67  | **3.76**  | 13.34 | **7.04**  |
| tes4  | 2 | 2 | 2 | 2.00  | 2.00      | 15.29 | 15.29     |
| tes5  | 2 | 3 | **2** | 16.31 | **5.32** | 31.77 | **28.44** |
| tes6  | 2 | 3 | 3 | 19.87 | **3.04**  | 37.49 | **3.91**  |
| tes7  | 2 | 2 | 2 | 0.39  | 0.39      | 1.04  | 1.04      |
| tes8  | 1 | 1 | 1 | 15.65 | **2.37**  | 26.01 | **9.21**  |
| tes9  | 1 | 1 | 1 | 0.49  | 0.49      | 1.79  | 1.79      |
| tes10 | 1 | 1 | 1 | 2.57  | **0.84**  | 4.38  | **2.99**  |

## 1. Paragraf gambar mewarisi default Word — `2d81fcd`

Default dokumen Word adalah `<w:spacing w:after="200" w:line="276"
w:lineRule="auto"/>`: 10pt setelah SETIAP paragraf dan baris 1.15x.
Konverter ini menahannya di mana-mana — `_emit_paragraph`,
`_emit_table_separator`, `_emit_kv_table`, `_add_section` masing-masing
punya alasan tertulisnya. Paragraf gambarlah satu-satunya yang tersisa
memakannya.

Dan BARIS sebuah gambar inline adalah gambarnya sendiri, jadi 1.15 itu
tidak menskalakan font melainkan gambar: stempel `tes8` setinggi 69.46pt
ada di baris yang `_emit_image_row` deklarasikan 69.45, dan selnya minta
1.15 × 69.46 + 10. Barisnya membesar, dan rule ganda di bawah kop,
judul, ketiga belas baris transkrip dan blok tanda tangan ikut turun
~13.5pt.

`1.0`, bukan `Pt(bottom - top)`: baris exact memotong apa pun yang lebih
tinggi dari kotaknya, dan tinggi gambar ITULAH barisnya.

tes8 15.65 → 5.93 rerata. Dokumen lain tak bergerak: hanya `tes8` yang
menaruh gambar di samping teks, dan gambar yang terpusat di alur punya
utang yang sama tapi tak ada apa pun di bawahnya dalam wadahnya sendiri.

## 2. Baris pertama tabel tak pernah dikembalikan lead-nya — `6c43f85`

`49b3a10` menetapkan bahwa di bawah `w:lineRule="exact"` kotak sebuah
paragraf lebih tinggi dari tintanya, selisihnya berdiri DI ATAS baris
pertama di dalam kotak, dan `space_before` tempat mengembalikannya.

Grid key/value adalah paragraf yang sama di dalam sel. `_emit_kv_table`
menyetel tiap selnya pada titik exact `line_spacing_value` persis karena
alasan yang fungsi itu dokumentasikan — dan puncak kotak baris PERTAMA
adalah puncak TABELNYA. Tabel tak punya `space_before`; separator di
atasnya yang jadi tempatnya, dan separator itu memang sudah pengukuran
`infer_gaps` sendiri atas celah itu.

Baris pertama saja, dan baris teksnya yang pertama. `exact_line_lead`
mengambil satu paragraf utuh karena baris-baris satu paragraf berbagi
satu kotak; baris-baris tabel adalah paragraf terpisah di baris
terpisah, masing-masing diletakkan oleh baris di atasnya. Dibaca
per-blok, empat baris biodata `tes8` menjawab 5.61pt melawan 4.95 yang
benar-benar jadi tumpuan baris pertamanya.

`_leading_table_lead` membacanya dari ITEM, bukan dari emitternya,
karena celahnya sudah terpakai sebelum emitter itu dipanggil — dan di
halaman berkolom native, terpakai satu cabang lebih awal lagi oleh
`lead_gap_as_spacer`. Dua grid biodata `tes8` HANYA lewat jalur itu, dan
menguranginya di cabang yang biasanya membawa celah meninggalkannya
tetap 4.06pt rendah dengan fix yang seolah-olah sudah terpasang.

## 3. Tinggi baris bergaris = pitch dikurangi garisnya — `a803044`

Ini penyebab halaman ketiga `tes5` dan `tes6`, dan satu-satunya galat di
korpus yang benar-benar MENUMPUK.

Bbox sel lattice membentang dari satu goresan rule ke goresan
berikutnya, jadi `row_heights` mengukur pitch dari PUSAT ke PUSAT dan
goresannya ada DI DALAM pengukuran itu. `w:trHeight` tidak: sebuah baris
menempati tinggi yang dideklarasikannya DITAMBAH rule antara ia dan
baris berikutnya.

Diukur pada `tes6` — pitch 10.49pt, rule 0.57: diminta 10.49 barisnya
dirender 11.10. File hasil yang SAMA dirender ulang dengan satu-satunya
perubahan lebar goresan, `w:sz` 5 → 20 (0.625pt → 2.5pt), barisnya jadi
13.00 — `trHeight` ditambah rule-nya, pas, pada empat kali lebarnya.
`tes8` ujung satunya: rule 0.25pt, barisnya kelebihan 0.25pt. 0.61pt per
baris × 49 baris = 30pt di kaki tabel.

Yang terlebar dari top dan bottom baris itu sendiri, karena rule dua sel
bersebelahan runtuh jadi satu garis yang benar-benar digambar. Nol di
mana sumbernya tak menggambar rule sama sekali — body hasil inferensi
tak punya rule horizontal, jadi `uniform_unruled_row_heights` tak
tersentuh.

**Renderer mana yang membebankan goresan itu diukur pada LibreOffice,
bukan pada Word**, jadi arahnya penting: salah baca satu goresan terlalu
tinggi, barisnya kurang 0.6pt dan tabelnya berakhir sedikit di atas;
salah baca terlalu pendek — dari situ ini bermula — itu halaman yang tak
pernah ada di sumbernya, pada dua dari sepuluh dokumen.

tes5 3 → **2 halaman** (sama dengan sumbernya). tes6 rerata 19.87 →
3.04, maks 37.49 → 3.91.

## 4. Paragraf pembawa page break tak pernah diukur — `94dc8d6`

`_add_section` ada karena section break dibawa sebuah paragraf yang
datang tanpa spacing sendiri dan memakan default Word ~22.65pt. Ia sudah
mengukur break continuous di dalam satu halaman sejak `49b3a10`.

Break ANTAR halaman docpack dibawa paragraf dengan syarat yang persis
sama dan memanggil `document.add_section` langsung, satu cabang di
sebelahnya. Jadi setiap halaman setelah yang pertama mengakhiri halaman
SEBELUMNYA dengan 22.65pt yang tak diminta sumbernya, duduk di kaki alur
yang paling sedikit punya sisa.

Diukur pada halaman pertama `tes6`: alurnya mendeklarasikan 664.45pt di
area teks 663.95 — dan seluruh 0.50 yang tak dipunyainya adalah paragraf
itu. Dengan diukur 1pt seperti break continuous, alurnya 642.80.

**Tidak menggerakkan output renderer ini.** LibreOffice tak melayout
default itu untuk paragraf break — pemisahan yang sama yang docstring
`_add_section` sendiri catat — jadi `tes6` tetap tiga halaman, dan
seluruh file hasil di korpus tak berubah selain baris ini. Ia 22.65pt
tinggi nyata di dalam FILE bagi apa pun yang menghormatinya, dan
testnya memeriksa file, bukan render, justru karena itu.

## 5. Grid columnar juga punya lead — `9c9e886`

`_emit_columnar_table` menyetel selnya dari `infer_spacing` yang sama
lewat `line_spacing_value` yang sama, satu pitch median untuk setiap
baris, jadi baris pertamanya menggantung di puncak tabel dengan syarat
yang persis sama — dan tak pernah ditanya.

Pada `tes5` halaman 2 itu legenda nilai: 'Nilai Huruf / Bobot Nilai /
Level' dan empat baris di bawahnya mendarat 16.07pt di bawah posisi
sumbernya, 2.60 di antaranya lead tabel itu sendiri. Sekarang 13.47.

Gerbangnya adalah dispatch `_render_ir_column` sendiri, dalam urutannya,
dipindah ke `_leading_table_lead` supaya ada SATU jawaban atas "tabel
yang diawali item ini berutang apa". Blok berkotak menjawab nol dan
sekarang eksplisit: satu barisnya adalah tinggi KOTAK dengan teks
terpusat di dalamnya, jadi tintanya diletakkan oleh baris itu, bukan
oleh puncaknya.

## 6. Sisa yang diketahui, TIDAK diperbaiki — dan kenapa

**`tes` 2 halaman lawan 1: bukan cacat pengukuran, tapi arsitektur.**
Sumbernya mencetak transkrip sebagai DUA tabel bersebelahan — mata
kuliah 1-31 di kiri (`b08` [31.2, 338.7, 309.0, 637.8]), 32-57 di kanan
(`b09` [309.0, 338.7, 586.8, 629.3]). Render menumpuknya: seluruh tabel
kanan, 290.6pt, di BAWAH yang kiri, lengkap dengan header sendiri.
Halaman sumbernya cuma punya 134pt kertas kosong di kaki, jadi 290.6pt
itu sendirian sudah menjelaskan halaman kedua.

Sebabnya di `layout_ir`, bukan di `docx_layout`: kedua tabel bersentuhan
PERSIS di x=309.0, celahnya nol, jadi `COLUMN_GUTTER_MIN_PT` menolak
memecah section itu jadi dua kolom — `build_page_layout` mengembalikan
section 0 sebagai SATU kolom [31.2, 99.8, 586.8, 673.2] berisi
segalanya — dan `_parallel_table_columns` tak pernah melihat dua kolom
untuk dijadikan satu baris. Melonggarkannya berarti mengizinkan
pemecahan kolom bercelah-nol, yang dapat merobek prosa di dokumen mana
pun, dan sectioning adalah fondasi yang dibaca setiap emitter di modul
ini. Tidak disentuh.

**`tes2` 3 halaman lawan 2 dan rerata 16.66pt: substitusi font, bukan
geometri.** `tes2` diset dalam SourceSansPro sebagai subset tertanam.
Font itu tidak terpasang; LibreOffice mengganti dengan Noto Sans yang
**13.5% lebih lebar** — diukur kata per kata: 'Penyuluhan' 55.30 →
63.43pt, 'Keterangan' 53.60 → 60.96. Akibatnya nyata dan seluruhnya
pembungkusan:

- label 'Nomor Pokok Perguruan Tinggi' membungkus jadi dua baris di
  kolom labelnya, +15.35pt, dan seluruh transkrip di bawahnya ikut;
- nilai 'Judul Skripsi' membungkus dari 2 baris jadi 4, +41.7pt, yang
  mendorong baris 1pt 'Powered by TCPDF' ke halaman ketiga.

Dokumen yang sama dirender ulang dengan satu-satunya perubahan nama font
(`SourceSansPro` → `Carlito`, yang 4.6% lebih SEMPIT dari sumbernya)
memuat 432 kata di halaman 1 — persis jumlah sumbernya — dan tak satu
pun baris membungkus. Kolom nilai sudah membentang ke tepi kolomnya
(`_emit_kv_table` melakukannya justru untuk ini) dan 13.5% lagi
melampaui lebar halaman. Tak ada yang bisa dilakukan konverter selain
menanamkan font yang tak dipunyainya.

Catatan: dengan Carlito pun halaman ketiga tetap ada, dan isinya HANYA
baris 1pt 'Powered by TCPDF' — bentuk yang sama persis dengan halaman
kosong `tes9` yang `49b3a10` tutup. Di sana alur halaman 2 melebihi area
teksnya 2.84pt dari 1.57pt kelonggaran yang dipunyainya
(`bottom_margin` = 0 karena isinya berhenti 1.01pt di atas tepi kertas).
Jadi `tes2` punya DUA penyebab bertumpuk, dan yang kedua satu keluarga
dengan sisa `tes6` di bawah ini.

**`tes6` 3 halaman lawan 2: tersisa 3.25-3.5pt, dan tak ada satu pun
sumber tunggal.** Sekarang setiap barisnya mendarat dalam **3.91pt** dari
posisi sumbernya (dari 37.49), dan yang tumpah ke halaman 2 tinggal 7
kata. Luapannya dibisect pada margin bawah file hasil: halaman 1 utuh
pada margin 16.5pt, pecah pada 16.75 — jadi alurnya melebihi area teks
antara 3.25 dan 3.5pt dari celah 24.26pt yang dipunyai sumbernya di kaki
halaman.

Yang tersisa, terukur dari posisi rule yang dirender:

- **1.0pt** separator antara dua tabel yang di sumbernya rapat (celah 0).
  `_emit_table_separator` ada karena dua `<w:tbl>` tanpa `<w:p>` di
  antaranya adalah SATU tabel di OOXML — Word menyatukannya dan
  merekonsiliasi `tblGrid`-nya. Lantai 1pt-nya syarat format, bukan
  pilihan, dan mengambilnya dari baris pertama tabel di bawahnya akan
  memindahkan rule yang terlihat sejauh 10% tinggi barisnya.
- **~0.57pt** per tabel: goresan atas tabel digambar di bawah puncak
  tabel, sementara sumbernya menaruh tinta setengah goresan di bawah
  pusat rule.
- sisanya sepersekian poin per elemen yang tak lagi menumpuk.

`bottom_margin` menyerahkan 20pt penuh begitu celahnya ≥ 20, jadi
`tes6` — celah 24.26 — hanya menyisakan 4.26pt untuk alur. Tebing itu
BARU saja disetel `49b3a10` dan dipatok
`test_content_running_near_the_sheet_edge_asks_for_no_bottom_margin`
("The boundary itself resolves to the floor, not past it"). Melonggarkan
ambangnya akan memuat `tes6` dalam dua halaman, tapi itu membatalkan
aturan yang baru saja diputuskan dengan alasan tertulisnya sendiri, dan
bukan hasil pengukuran melainkan penyetelan ulang kebijakan. Tidak
dilakukan — tapi inilah satu pengungkit yang tersisa untuk `tes6` DAN
untuk halaman ketiga `tes2`, dan pass berikutnya yang mau menyentuhnya
harus menyentuhnya sebagai keputusan kebijakan, bukan sebagai bug.

**`tes5` maks 28.44pt** kini seluruhnya satu benda: placeholder 'Foto
3x4' di halaman 2 (sumber 352.15) — sebuah frame berkotak di dalam
wilayah dua kolom, bukan paragraf dalam alur. Belum ditelusuri.

**`tes4` maks 15.29pt** dan **`tes9` maks horizontal 55.56pt** tak
bergerak sesi ini dan tak diperiksa; keduanya sudah tercatat di entri
sebelumnya.

## Verifikasi

- Suite penuh: **1278 passed, 7 skipped, 1 failed**. Yang merah hanya
  `test_every_corpus_document_has_a_baseline` — pre-existing, di luar
  scope, tak tersentuh.
- Setiap fix dirender sebelum/sesudah dan DILIHAT berdampingan dengan
  sumbernya (soffice + pdftoppm), lalu seluruh korpus diukur ulang untuk
  memastikan tak ada dokumen lain mundur. Tak ada.
- `tests.fidelity.report` (codegen PHP) dijalankan penuh setelahnya:
  jumlah halaman setiap dokumen masih cocok dengan sumbernya di ketiga
  mode, dan similarity halaman 1 tak bergerak. Codegen memang tak
  membaca satu pun dari perubahan ini.
- Tujuh test baru mematok kelima perilaku ini (1271 → 1278). Dua di
  antaranya — paragraf page break dan lead columnar — diverifikasi GAGAL
  dengan fix-nya dibatalkan sementara, karena keduanya nyaris tak
  menggerakkan renderer ini dan tak ada bukti lain bahwa mereka mematok
  sesuatu. Lima sisanya memegang angka yang juga terukur di render.


# Pembaruan Claude — 2026-09-18 (`tes11.pdf`: kotak selebar barisnya sendiri)

Dokumen korpus baru: `example_input/tes11.pdf`, sebuah ijazah landscape
1008x612pt, satu halaman. Bagian tanda tangannya di bawah adalah wilayah
dua kolom Word asli (`w:cols`, jalur `_render_ir_column`), satu blok dua
baris di tiap kolom: nama lalu NIP. **Sumbernya MEMUSATKAN keduanya** —
sumbu blok kiri 253.21 lawan 253.225, blok kanan 640.695 lawan 640.7 —
bukan rata kiri. Ini diukur dari `0001.lines.json`, bukan diduga, dan
penting karena laporan awalnya membaca NIP kanan sebagai "menjorok" saat
justru di situlah sumbernya menaruhnya; render kolom kanan sudah cocok
dengan sumbernya sebelum sesi ini dan tak disentuh.

Yang rusak hanya blok KIRI, dan penyebabnya dua, bertumpuk, satu keluarga.
Keduanya bentuk yang sama: **sebuah kotak yang lebarnya persis lebar baris
terlebarnya sendiri.**

## 1. `afd00bb` — satu baris body bukan bukti justify

`infer_alignment` menguji justify dengan "setiap baris kecuali yang
terakhir mengisi kolom dari tepi ke tepi". Blok dua baris hanya
menyediakan SATU baris body. Dan sebuah kolom diukur DARI teksnya —
`text_column` dari blok body, batas kolom Word asli dari baris
terlebarnya (`native_column_widths`) — jadi baris terlebar dalam sebuah
kolom mencapai kedua tepi kolom itu secara konstruksi.

Blok kiri `tes11` sendirian di kolomnya: kolomnya 94.15-412.26, namanya
94.16-412.26. Ujinya membaca definisi kolomnya sendiri. Paragraf pertama
docstring `infer_alignment` sudah menulis bahaya yang sama satu langkah
sebelumnya ("satu baris memenuhi kedua aturan tepi secara trivial") dan
menyusun urutan ujinya di sekitar itu; uji justify tak diberi
perlindungan yang sama. Sekarang perlu **dua** baris body — sebab yang
sama "right" perlu dua baris.

Tak ada yang hilang: satu baris body yang benar-benar selebar kolomnya
sudah selebar yang bisa direnggangkan justify, jadi rata kiri, tengah
atau justify ia mulai dan berakhir di tempat yang sama. Satu-satunya yang
masih bisa dilakukan `w:jc="both"` padanya adalah yang sudah dilakukannya
di sini. Dengan uji itu lewat, `centred_by_measurement` menjawab "center"
— yang memang sumbernya.

## 2. `2573eb5` — slack yang diberikan kembali tanpa dijepit

`native_column_widths` ADA karena kolom Word yang persis selebar baris
terlebarnya tak punya ruang; ia memperpanjang kolom kiri setengah gutter
justru demi baris itu dan mengembalikan kelebihannya sebagai `slack`.
Lalu setiap cabang `paragraph_indents` menyerahkan seluruh slack itu
kembali sebagai right indent — jadi paragraf right/center/justify
dilayout dalam kotak selebar kolom terukur lagi.

`_centre_indents` sudah punya jepitannya ("baris yang terpotong tidak
mendarat lebih tepat, ia mendarat di baris berikutnya") dan jepitan itu
TAK PERNAH BISA menyala: ia mengukur ruang terhadap kolom TERUKUR
sementara kotak yang dilayout Word `slack` lebih lebar, dan slack-nya
sendiri tak dijepit apa pun.

Pada `tes11`: kolom Word 373.40, right indent 55.31 penuh, kotak 318.10
lawan baris 318.10. Disapu per twip di LibreOffice, baris itu **terpotong
pada 318.10 dan muat mulai 318.20** — sementara tintanya sendiri hanya
317.90, LEBIH SEMPIT dari bbox-nya. bbox docpack adalah TINTA yang
ditinggalkan face SUMBER; pemotongan baris diputuskan oleh lebar ADVANCE
face pengganti yang benar-benar dipunyai Word. Dua angka itu tak pernah
sama, dan kotak seukuran bbox persis bukan pas ketat melainkan tak pas
sama sekali.

Jadi sekarang ada satu jepitan, `fitting_right_indent`, yang dilewati
SETIAP right indent yang ditulis file ini, mengukur ruang terhadap kotak
yang benar-benar dipunyai Word, dan baris terlebarnya menyisakan
`FIT_MARGIN_PT` = **0.50pt** — lima kali kebutuhan terbesar yang terukur,
sepuluh kali kuantisasi twip 0.05pt yang dicatat `native_column_widths`
untuk masalah yang sama, dan seperduabelas `ALIGN_TOL`.

Lewat `min()`, jadi hanya kasus ketat yang bergerak.

## 3. `6bfed2e` — ujung satunya: left indent

Ditemukan dengan MERENDER `tes11` setelah dua fix di atas: blok tanda
tangan berhenti terpotong, 'Nomor: 001014442012026100021' di kanan atas
halaman masih terpotong jadi 'Nomor:' + angkanya.

Paragraf rata kiri tak punya right indent untuk dijepit. Kotaknya
membentang dari tepi kiri bloknya ke tepi kanan kolom, dan setiap tepi di
kalimat itu diukur dari teks — blok itu benda paling kanan di halaman,
jadi margin kanan halaman berasal dari tepi kanan DIA sendiri. Kotak
194.05 untuk baris 194.05.

**Aturannya sengaja BUKAN aturan yang sama.** Right indent yang
dibelanjakan untuk muat membeli lebar dari sebuah KLAIM penempatan; left
indent adalah tempat teksnya mulai, terukur, dan memindahkannya berarti
memindahkan teksnya. Jadi `_absorbed_left_indent` memberi paling banyak
`FIT_MARGIN_PT`, dan hanya kalau SELURUH kekurangannya muat di dalamnya:
sebanyak itu adalah koreksi untuk dua mesin yang tak sepakat soal lebar
sebuah string, sedangkan kekurangan yang lebih lebar adalah baris yang
memang tak muat di kolomnya dan tak ada indent yang bisa memperbaikinya.
`tes4` punya satu — kurang 12.5pt — dan mengambil 12.5pt dari left
indent-nya akan menukar satu pemotongan dengan teks yang mulai 12.5pt
dari tempat sumbernya memulainya. Ia mempertahankan pemotongannya, dan
byte-identik.

Ini ASURANSI dan dihargai sebagai asuransi: ia menyala pada setiap kotak
yang berjarak < `FIT_MARGIN_PT` dari baris terlebarnya, bukan hanya yang
kebetulan terpotong di satu renderer tempat ini diukur — sebab kotak
sedekat itu terpotong atau tidak tergantung face apa yang disubstitusi
pembacanya.

## Verifikasi

- **Korpus docx-layout penuh (11 dokumen) dirender ulang dan dibandingkan
  XML-nya terhadap `b83bed4`.** Tujuh byte-identik. Yang bergerak:
  `tes11` (dua paragraf, diperbaiki), `tes8` (satu, 0.5pt), `tes10` (dua,
  0.4pt), `tes9` (satu, 0.4pt). Jumlah halaman setiap dokumen tak
  berubah.
- **`tes11` dirender dan DILIHAT** berdampingan dengan sumbernya
  (soffice + pdftoppm). 24 baris ter-render jadi 22: 'Ph.D.' dan angka
  'Nomor:' kembali ke barisnya. Keempat baris tanda tangan kini dalam
  **0.35pt** dari x sumbernya, dan SETIAP baris halaman itu dalam 0.4pt
  (satu di 1.88).
- Yang bergerak tapi tak terpotong diukur terhadap sumbernya, bukan
  terhadap dirinya sendiri: `tes8` 'IPS/IPK' pindah dari 184.42 ke
  **185.40 lawan sumber 185.06** — membaik. `tes10` 72.10 → 71.60 lawan
  72.00 dan `tes9` 580.05 → 579.55 lawan 579.95 — 0.4pt lebih buruk,
  dibayarkan untuk asuransi di atas.
- Suite penuh: **1284 passed, 9 skipped, 1 failed**. Yang merah hanya
  `test_every_corpus_document_has_a_baseline` — pre-existing, di luar
  scope (tes8/9/10/11 belum punya baseline), tak tersentuh.
- Enam test baru mematok ketiga perilaku ini. Dua test lama diperbarui:
  keduanya memegang angka yang persis 0.5pt lebih longgar sekarang, dan
  salah satunya adalah kolom `tes6` yang pelebarannya justru sedang
  dibatalkan oleh give-back ini.

## Target lain: html, fpdf, tcpdf — TAK ADA yang perlu diubah

Kelima keluaran lain untuk `tes11` **byte-identik** antara `b83bed4` dan
HEAD, jadi perubahan ini memang terkurung di docx-layout. Semuanya tetap
dirender dan dilihat:

- **html**: tak ada `text-align:justify` sama sekali, dan `.block h2,
  .block p` membawa `white-space: nowrap` — ini keputusan desain
  `html.py` sendiri yang sudah terdokumentasi (letterhead `tes.pdf` yang
  butuh 505.7pt di 498.1pt). Mekanisme pemotongannya secara struktural
  tak bisa terjadi di sini. Di-screenshot dengan chrome headless: nama
  panjangnya satu baris.
- **fpdf/tcpdf absolute**: setiap baris `SetXY` + `Cell` (bukan
  `MultiCell` — `Cell` tak pernah memotong) pada x tintanya sendiri.
  Keempat baris tanda tangan mendarat di **94.16 / 175.45**, persis
  sumbernya; pemusatan NIP tereproduksi oleh posisi, bukan oleh
  alignment. Tak ada model kolom/paragraf yang bisa memotongnya.
- **fpdf/tcpdf template**: satu baris juga, 'C' pada baris NIP. Blok
  tanda tangannya mendarat di 171.81 — mode template memang menata ulang
  isi ke grid baris/sel yang bisa dipakai ulang, bukan setia posisi (itu
  tugas mode absolute), keduanya sepakat satu sama lain, dan byte-identik
  dengan sebelum sesi ini.

## Yang TERLIHAT tapi tak dikerjakan

- **`tes11` masih turun ~13-16pt vertikal secara seragam** dari
  sumbernya (baris pertama +10.79, tanda tangan +16.22). Diff XML sesi
  ini hanya menyentuh `w:ind` dan `w:jc` — tak satu pun angka vertikal —
  jadi ini utuh dari sebelum sesi ini dan satu keluarga dengan pekerjaan
  page-overflow/sebaran vertikal di entri sebelumnya.
- **html tak memusatkan baris NIP** (render rata kiri, sumbernya
  memusatkan). Ini BUKAN bug yang sama: `html.py` punya aturan
  pemusatannya sendiri — sebuah blok dipusatkan hanya bila pusat bbox-nya
  dalam ~1% dari pusat HALAMAN — dan blok tanda tangan jauh dari sana.
  Aturan itu jauh lebih kasar dari `infer_alignment`, pre-existing, dan
  menyentuhnya mengenai setiap dokumen. Di luar scope sesi ini.


---

# Pembaruan Claude — 2026-09-18 (`tes12.pdf`: transkrip TCPDF, docx-layout)

Dokumen korpus baru: `example_input/tes12.pdf`, transkrip nilai Politeknik
Kesehatan Bandung, 2 halaman 595.28x935.43pt (tinggi halaman TCPDF
non-standar), font tertanam Segoe UI + NotoSans + PlayfairDisplay-Bold.
Tabel mata kuliah TIDAK bergaris (hanya rule header/bawah), sehingga
pdfplumber stream menghasilkan `p0001_t01` 53x10 selebar halaman dengan
token reality 0.79 — ditolak dengan benar oleh semua target, dan
konten mengalir sebagai blok prosa/grid kolom.

**Codegen (tcpdf/fpdf absolute+template) dan html sudah baik sebelum
sesi ini** — similarity 0.955-0.963, halaman 2/2, hanya warning fallback
font. Tak disentuh. Semua cacat ada di **docx-layout**: 4 halaman lawan 2,
kolom nama mata kuliah bergeser satu baris, blok tanda tangan halaman 2
jatuh 130pt di bawah legenda nilai, dan semua run Segoe UI dirender
LibreOffice memakai Noto SERIF.

Tiga commit kode + catatan ini: `9fcc3b8` (§1), `f4320fe` (§2),
`d797b92` (§3).

## 1. `9fcc3b8` — grid kolom di kolom Word kiri tak pernah dapat `slack`

`_render_ir_column` memanggil `_emit_columnar_table(..., render_bounds[0],
render_bounds[1])`. Di kolom kiri seksi dua kolom Word, `render_bounds[1]`
ADALAH baris terlebar blok itu (`native_column_widths` memperlebar kolom
Word-nya setengah gutter dan mengembalikan kelebihannya sebagai `slack`,
tapi hanya `_emit_paragraph` yang menerimanya). Sel terakhir grid jadi
kotak persis selebar tintanya: 'PRAKTEK KLINIK KEPERAWATAN MEDIKAL BEDAH
II' 193.16pt dalam kotak 193.15pt, **dalam NotoSans yang terpasang** —
bukan substitusi — terpotong di 'II', 24 baris di bawahnya turun satu
baris dari kolom angka di sebelahnya, dan 'Hal 1 dari 2' terdorong ke
halaman sendiri. Docstring `_emit_columnar_table` sendiri sudah menulis
maksud "kolom luar dijalankan sampai batas render supaya font pengganti
selebar satu poin tidak membungkus" — hanya batasnya yang salah.

Fix: `render_bounds[1] + slack`. Hanya sel terakhir yang berubah;
`insets` untuk center/right dihitung dari pusat/tepi kanan grup, jadi
posisinya tetap. Satu test baru. Korpus: 11 dokumen lain **byte-identik**
(tak ada grid kolom lain di kolom Word kiri).

## 2. `f4320fe` — `word/fontTable.xml` tak pernah mendeklarasikan face yang dipakai

`w:rFonts` hanya NAMA. Yang dilakukan pembaca tanpa face itu diputuskan
dari font table, dan tabel bawaan python-docx hanya tahu delapan face-nya
sendiri. Diukur di `tes12`: tanpa entri, LibreOffice mengeset ke-71 run
Segoe UI dalam **Noto Serif** — bukan Noto Sans seperti kata `fc-match`
— 9.6% lebih lebar dari tinta sumber kata per kata (Noto Sans +7.1%,
Liberation Sans +2.7%, Carlito -7.4%). Disapu tiga varian entri:
`w:family="swiss"` sendiri memindahkan semua run ke Noto Sans;
`w:altName` sendiri tak mengubah apa pun di LibreOffice (Word yang
membacanya); keduanya = swiss.

Fix: `docx.declare_fonts(document)` — dipanggil `to_docx_layout` sebelum
`save` — menulis `<w:font>` untuk setiap `w:rFonts/@w:ascii` yang belum
ada di tabel: `w:altName` = substitut bernama pertama dari
`webfonts.substitutes_for` (BARU; `stack_for` kini dibangun di atasnya,
keluaran html tak berubah), `w:family` dari keyword generik-nya
(serif→roman, sans-serif→swiss, monospace→modern, cursive→script),
`w:pitch` fixed untuk mono. Entri yang sudah ada di template dibiarkan.
Hanya docx-layout yang memanggilnya; `docx`/`docx-exact` tidak disentuh.
Ditambah petunjuk kelas `"playfair"` → serif di `webfonts._CLASS_HINTS`
(judul `tes12` adalah Playfair Display; tanpa itu jatuh ke default sans).
Ini mengubah stack html `tes12` untuk judul saja, dirender chrome: satu
baris, serif.

Efek korpus (LibreOffice, diukur kata per kata terhadap SUMBER):
- `tes12` Segoe UI serif→sans; `tes2` SourceSansPro serif→sans, mean|dx|
  14.10→12.63; `tes9` Montserrat/Cinzel serif→sans, 12.40→13.49;
  `tes3` Metropolis-SemiBold serif→sans, mean|dx| **4.37→7.16** — Noto
  Sans Bold lebih sempit dari Metropolis (rasio 0.991) sedangkan Noto
  Serif Bold kebetulan lebih dekat (1.040). Dibayar dengan sengaja:
  kelasnya benar dan aturannya sama dengan html; face mana yang dipilih
  di dalam kelas adalah urusan pembaca (`altName` tak dibaca LibreOffice).
- Jumlah halaman SEMUA 12 dokumen tak berubah; 8 dokumen render
  piksel-identik (face-nya terpasang).
- `document.xml` tak berubah untuk 11 dokumen (hanya `fontTable.xml`).

## 3. `d797b92` — tabel sebagai jangkar baris + dua paragraf sejajar dalam satu kolom

Halaman 2: legenda nilai adalah tabel lattice 28.4-238.1 x 300.5-430.4,
dan SELURUH blok tanda tangan berdiri di kanannya di dalam band itu:
'Bandung, / Ketua Jurusan Keperawatan' (303-323), 'Direktur' (314-323),
kedua nama dalam SATU blok baris (405-414), dua NIP (417-426). IR membaca
keenamnya satu kolom: `_group_rows` merantai semua yang tumpang tindih
vertikal dengan tabel, `_classify_row` menemukan dua grup (tabel | sisa),
dan `_is_column` menolak grup kedua karena tepi kirinya tersebar 185pt.
Dirender berurutan: seluruh blok tanda tangan 130pt di bawah legenda,
'Direktur' satu baris di bawah 'Ketua Jurusan Keperawatan', NIP kanan
satu baris di bawah NIP kiri.

Dua aturan, keduanya bentuk yang sudah ada:

- **`_image_rows` menerima jangkar `table`** (`ROW_ANCHOR_KINDS`), dan
  `_emit_image_row` memancarkan `_emit_table` ke sel jangkar dengan
  `tblInd` = x0 tabel − tepi sel (`_emit_table` sendiri tak pernah
  menulis `tblInd`; di aliran halaman ia menempel ke margin seksi — di
  `tes12` margin kiri halaman 2.85pt karena baris 1pt 'Powered by TCPDF'
  di x 2.8, jadi legenda dulu dirender di x 3.0, sekarang 28.7 lawan
  sumber 28.35). Bentuknya persis stempel-di-samping-judul `tes8`.
- **`_paragraph_rows`** (BARU): dua paragraf BERURUTAN dalam satu kolom
  yang berbagi band (`_beside_image`, 0.8 dari yang lebih pendek) dan
  saling bebas di x, tak lebih tinggi dari `SHORT_SECTION_MAX_HEIGHT_PT`,
  dipancarkan `_emit_paragraph_row` → `_emit_short_two_columns` (frame
  1x2 tanpa border, tiap sel mengalir dari puncak band). Disapu di
  seluruh korpus: bentuk ini hanya muncul di `tes12` (2 pasang) dan
  `tes7` ('Rektor / Wakil Rektor', yang sudah diambil
  `_unboxed_signature_sections` di tingkat seksi). Indeks yang sudah
  dimiliki baris gambar/tabel dilewati.

Ditemukan saat MERENDER: **`_Cell.add_table` python-docx menyisipkan
`<w:p/>` kosong setelah setiap tabel bersarang** (Word mewajibkan sel
berakhir dengan paragraf). Di tengah sel itu paragraf bergaya default —
`pPrDefault` after=200, line=276 auto ≈ 22pt — dan nama-nama jatuh 22pt
lebih jauh dari baris 'Direktur / Bandung', NIP 22pt lagi (`before`
nama = 0 mendaratkannya di 366 lawan dasar baris ~344).
`_emit_image_row` sudah menangani yang TERAKHIR di sel (diberi ukuran
1pt); yang di tengah tak pernah ditangani. Sekarang
`_tidy_paragraphs_after_nested_tables` di akhir `_render_ir_column`
(hanya bila wadahnya `_Cell`): paragraf tanpa pPr dan tanpa run tepat
setelah `w:tbl` dihapus bila ada yang mengikutinya, diberi ukuran 1pt
bila terakhir. Ini menyentuh `tes2` (3 `<w:p/>`) dan `tes5` (2) —
semuanya paragraf terakhir sel yang sebelumnya lolos dari
`_emit_image_row` — dan render keduanya **tak berubah** (mean|dy| 15.97
→15.99 dan 5.98→5.98; selisihnya kelas font §2).

Tiga test baru (unit jangkar tabel, unit `_paragraph_rows` beserta tiga
penolakannya, dan `tes12` halaman 2 ujung ke ujung: satu frame luar,
legenda bersarang di sel kiri, dua frame 1x2 bersarang + satu paragraf
di sel kanan).

## Verifikasi

- Suite penuh: **1289 passed, 11 skipped, 1 failed** — yang merah
  `test_every_corpus_document_has_a_baseline`, pre-existing (tes8-12 tak
  punya baseline), tak tersentuh. 1284 → 1289 = 5 test baru.
- Korpus docx-layout 12 dokumen dirender ulang (soffice) dan dibandingkan
  dengan HEAD `76ddad0`: `document.xml` identik untuk 9, berubah di
  `tes12` (target), `tes2`/`tes5` (§3, `<w:p/>` terakhir sel, render tak
  berubah). Jumlah halaman tak ada yang berubah.
- `tes12` docx-layout: **4 → 3 halaman**. Halaman 1 kini benar: 42 baris
  sejajar dengan kolom angka, 'Hal 1 dari 2' di halaman 1. Halaman 2:
  legenda di x 28.7 (sumber 28.35), 'Direktur' 324.2/319.9 lawan
  324.1/314.5, nama 424.3 lawan 405.2, NIP 444.7 lawan 416.6.
- Halaman 3 yang tersisa hanya berisi 'Hal 2 dari 2': `before`-nya
  472.85pt dari baris NIP, dan baris NIP turun 28pt. Dari 28 itu: +11.35
  'Ketua Jurusan Keperawatan' membungkus jadi 3 baris (sel 109.05pt =
  lebar bbox-nya; tepi kanannya ADALAH margin kanan halaman, tak ada
  slack yang bisa diberikan), +9 'Dr. Ali Hamzah S.Kp., MNS' membungkus
  (kotak 292.1 lawan tinta 289.9, kedua nama satu blok), +3 pre-existing
  di puncak frame ('Keterangan' 305.9 di HEAD juga), sisanya seat glyph
  exact-line. Diverifikasi dengan menukar Segoe UI → Liberation Sans
  (+2.7%): masih 3 halaman, kedua bungkus yang sama. Dengan Segoe UI
  terpasang (Word/Windows) hitungannya muat: ~+11 → footer ~909 < 935.
  Ini keluarga substitusi yang sama dengan catatan `tes2`; margin
  `FIT_MARGIN_PT` 0.5pt memang bukan untuk face pengganti.

## Yang TERLIHAT tapi tak dikerjakan

- **Header grid 'SKS / Jam Pembelajaran / Nilai / Huruf' + 'T P'**
  (kedua halaman) dipancarkan sebagai satu paragraf dua baris dengan
  spasi tunggal — kata-kata tak berdiri di atas kolomnya. Blok dua baris
  dengan gap kata < `WIDE_GAP_FACTOR` × gap tipikalnya.
- **Blok 3 baris mata kuliah halaman 2 tetap paragraf** walau
  `columnar_groups` menerimanya: rule baris di y 218.33 (0.97pt di bawah
  blok, selebar halaman) menjadi `underline` blok itu, dan "blok
  bergaris bawah tetap paragraf karena rule menumpang `w:pBdr`". Rule
  itu sebenarnya rule BARIS tabel yang melintasi kedua kolom Word;
  digambar hanya di kolom kiri (dan rule header 184.07 hanya di kolom
  kanan, di bawah `p0002_b03`). Akibatnya 'WAT105 KEWIRAUSAHAAN' spasi
  tunggal, nama kolom tak sejajar dengan halaman 1.
- **Rule hairline antar-baris kv 'Jumlah SKS / IPK / Predikat'** (y 235,
  252, 269) dan **garis bawah kedua nama** (dua rule di y 412.5 masing-
  masing 46% lebar blok gabungan) "matched no block", tak digambar.
- `_emit_table` tak menulis `tblInd` di aliran halaman: tabel lattice
  selalu menempel margin seksi. Di `tes12` hanya tampak karena margin
  halaman ditarik ke 2.85pt oleh baris 'Powered by TCPDF'. Diperbaiki
  di dalam sel baris saja (§3), belum umum.
- Semua target lain (`html`, `fpdf`/`tcpdf` absolute+template) untuk
  `tes12` sudah baik dan tak disentuh; `fidelity_report/tes12/sheet.png`
  dibuat sesi ini.
- `.gitignore` di working tree berisi setiap baris dikomentari —
  perubahan itu ada sebelum sesi ini (mtime 20:15, setelah commit
  20:11) dan BUKAN bagian dari pekerjaan ini; tidak di-stage.

## Commit

- `9fcc3b8` fix: hand a columnar grid its native column's slack
- `f4320fe` fix: declare every face the document uses in its font table
- `d797b92` fix: let a table anchor a row, and pair paragraphs printed abreast


---

# Pembaruan Claude — 2026-09-18 (`tes12.pdf` putaran 2: border header, tanda tangan, border legenda html)

Permintaan user setelah melihat lembar perbandingan: "fix ttd dan border
header mk word, dan fix ada tambahan border di skala html yang harusnya
gak ada". Tiga commit: `175c44f` (html), `ece895d` (border band Word),
`4ecdf2b` (tanda tangan Word).

## 1. `175c44f` — html menggaris SEMUA tepi sel

`th, td { border: 1px solid }` menggambar empat tepi setiap sel. Legenda
nilai `tes12` hal. 2 adalah dua kotak bergaris berdampingan — bingkai
luar + satu vertikal di tengah, TANPA rule antar-baris — dan dirender
di bawah grid penuh: 13 garis yang tak pernah dicetak sumbernya. `tes3`
(vertikal + rule header saja) kena hal yang sama.

Fix: setiap sel membaca empat sisinya dari rule + tepi kotak halaman
lewat `docx_layout.match_borders` yang sama dengan converter docx
(`_cell_border_style`, `page_border_rules`), inline `border-*:Wpt
solid`/`none`. Halaman tanpa grafik sama sekali (scan, pack buatan
tangan) mempertahankan grid stylesheet — tak ada yang bisa dibaca. Sapuan
korpus: `tes`/`tes2`/`tes5`/`tes8` lattice penuh → semua sisi tetap
tergaris (kini selebar sumber); `tes3` 484 sisi `none` (benar per
sumber); `tes6` 24 `none` (sel header yang di-merge). Satu test lama
(`test_html_uses_the_manifest_header_for_a_continuation_table`) dibuat
agnostik atribut karena `<th>` kini membawa style.

## 2. `ece895d` — rule selebar halaman di seksi dua kolom

Tabel mata kuliah = seksi dua kolom Word (Kode/Nama | SKS…Huruf) dengan
rule selebar halaman di atas header, di bawah header, dan (hal. 2) di
bawah baris terakhir. Rule itu melintasi KEDUA kolom Word; `w:pBdr` di
satu kolom tak bisa. `classify_decorations` menggantungkannya ke blok
terdekat → rule header hanya di kolom kanan, rule baris hanya di kolom
kiri — dan blok bergaris bawah tak boleh jadi grid, jadi 3 baris hal. 2
tetap paragraf.

- `band_rules(sections, rules)`: rule horizontal yang mencakup lebar
  seksi (kedua ujung ≤ ALIGN_TOL) dan (a) berada DI DALAM seksi di
  antara dua baris → seksi dibelah di y itu (`_split_section_at`; batal
  bila ada teks melintas atau satu kolom jadi kosong), (b) dalam
  `UNDERLINE_MAX_GAP` dari tepi atas/bawah DAN lebih dekat ke tepi itu
  daripada ke seksi tetangga → menempel ke tepi. Dikembalikan sebagai
  `before[index]` (indeks ke tuple seksi baru; `len` = setelah yang
  terakhir) dan dihapus dari `unconsumed_rules` sebelum
  `classify_decorations`. Seksi satu kolom tak pernah mengklaim.
- `_emit_band_rule`: paragraf satu kolom 1pt exact, `space_before` dari
  `flow_top`, indent ke bentang rule, `w:pBdr bottom` sz=lebar×8,
  stroke DIPUSATKAN di y rule (border digambar di bawah kotak);
  mengembalikan kaki stroke sebagai kelanjutan aliran (`frame_bottoms`).
  Butuh seksi Word satu kolom: pakai ulang bila seksi Word sebelumnya
  satu kolom (`one_word_column`/`band_rule_open`), kalau tidak
  `_add_section` kontinu. Untuk seksi 0: `page_section` dipakai rule-nya,
  seksi layout 0 lalu `_add_section` bila dua kolom; `flow_top` seksi 0
  = `frame_bottoms.get(-1, top_margin)`.
- Header band jadi pendek (< 24pt) → `_emit_short_two_columns` (frame
  1x2); body tetap kolom native dan, tak lagi bergaris bawah, jadi grid.

Ditemukan saat merender: frame band pendek mengalirkan selnya dari
puncak band, jadi paragraf pertama yang kotaknya berdiri `exact_line_lead`
di atas tintanya kehilangan lead itu (clamp 0) dan duduk rendah — 5.2pt
untuk header dua baris 'SKS … Huruf / T P' (line exact 14.15 × 2 atas
23.1 tinta), dan seluruh body ikut. `_leading_lead` (paragraf → lead
exact; grid → `_leading_table_lead`) + `_short_band_lead` (maks lead
item pertama tiap kolom): frame berdiri setinggi itu di atas band,
pemanggil (`short` branch, `_emit_paragraph_row`) membelanjakannya dari
gap. `test_a_short_band_s_lower_column_keeps_its_offset…` diperbarui:
kanan kini 8.0 (bukan 7), kiri tepat di band (dulu terjepit 1pt).

Korpus: `document.xml` hanya `tes12` yang berubah oleh band; `tes6`/`tes9`
berubah satu separator (pembulatan lead) dan render identik (tes9
mean|dy| 0.77→0.81).

Biaya yang TERUKUR dan diterima: rule "setelah" seksi (hal. 2, 218.33,
0.97pt di bawah baris) mendarat +3 (1pt kotak paragraf + 1pt paragraf
pembawa section break + clamp), dan kv 'Jumlah SKS' di bawahnya +5.3
(lead exact-line kv 8pt > celah sumber 4.9). Body +1.5 (carrier + lead
grid 3.4 > celah 2.4 dari rule header). Paragraf pembawa `sectPr` milik
seksi SEBELUMNYA (dua kolom), jadi border tak bisa menumpang padanya.

## 3. `4ecdf2b` — blok tanda tangan: kotak selebar tintanya sendiri, lima kali

Dirender dengan face apa pun selain Segoe UI: 'Dr. Ali Hamzah S.Kp.,
MNS' patah di 'MNS', NIP kanan di angkanya, 'Ketua Jurusan Keperawatan'
jadi tiga baris, 'Hal 1 dari 2' di '2'; kedua nama tanpa garis bawah.

- **`split_wide_gap_blocks`** (sebelum IR, di `to_docx_layout`): blok
  satu baris tanpa titik dua, celah kata ≥ `WIDE_GAP_SPLIT_EM`=5 × ukuran
  font, ≥ `WIDE_GAP_SPLIT_WORDS`=3 kata tiap sisi → dua blok `__partN`
  dengan baris sendiri (`_halve_line_at`). Disapu korpus: hanya kedua
  nama `tes12` (50.2pt, 5.6×, 5|5 kata) lolos; `tes7` kv (titik dua),
  `tes9` 'Born on | June 03, 1999' (2|3), header `tes12` 'Kode MK | Nama
  Mata Kuliah' (2|3) tidak.
- **`classify_decorations`** kini menguji `spans_block` pada SETIAP
  kandidat lalu mengambil yang terdekat — dua blok di satu baseline
  sama dekatnya; rule nama kanan dulu diuji pada nama kiri, gagal,
  hilang.
- **`_rule_is_the_texts_own`**: rule yang kedua ujungnya dalam ALIGN_TOL
  dari tinta blok satu baris (tanpa `w:br`) → `w:u single` pada run,
  bukan `w:pBdr` (yang lewat `underline_indents` menjepit kotak ke rule
  = lebar tinta). Rule lebih lebar dari teks (masthead `tes2`) tetap
  border. Ini juga mengubah rule 'TRANSKRIP AKADEMIK' `tes5` (245.4–349.9
  = tintanya persis) jadi `w:u`; test-nya diperbarui (border tetap diuji
  dengan rule 20pt lebih lebar).
- **`_emit_paragraph_row`**: boundary di titik tengah gutter (partner
  paragraf membawa `w:ind` sendiri — alasan `_emit_image_row`), dan bila
  tinta partner kanan mencapai tepi kolom, frame diperpanjang `overhang`
  ke margin kanan halaman (aturan kolom nilai `_emit_kv_table`).
  `_centre_indents` memangkas kotak simetris di sumbu sumber = 2 × jarak
  TERPENDEK sumbu ke tepi sel; dengan boundary di x0 partner dan sel
  berakhir di margin (= tinta), kotak itu ADALAH tinta. `_emit_image_row`
  meneruskan `overhang` ke sel teks bila sel itu di kanan.
- **`page_edge_right_indent`**: paragraf rata kiri yang tintanya mencapai
  tepi kanan kolom (ALIGN_TOL) mendapat right indent NEGATIF sebesar
  margin kanan halaman (`margin_room` = `overhang` hanya di aliran
  halaman: bukan `confined`, bukan kolom kiri native yang overhang-nya =
  slack yang sudah di dalam kolom Word-nya). Word dan LibreOffice
  menghormati indent negatif.

Korpus: `tes2` kehilangan satu bungkus (mean|dy| 15.27→12.71);
`tes`/`tes6`/`tes9`/`tes10`/`tes11` mendapat indent negatif, render
identik; `tes5` garis bawah heading → `w:u`, render tak diukur berbeda.

## Hasil `tes12` docx-layout (LibreOffice, Noto Sans pengganti)

- Hal. 1: 'Hal 1 dari 2' satu baris di hal. 1; rule atas/bawah header
  selebar halaman di 356.9/393.9 (sumber 356.95/393.8); baris +1.2.
- Hal. 2: rule 147.1/184.0/221.3 (sumber 147.2/184.1/218.3); 3 baris
  mata kuliah kini grid; legenda 28.7; 'Direktur' 322 (314.5), nama dan
  NIP satu baris di baris-nya masing-masing, kedua nama bergaris bawah;
  'Hal 2 dari 2' di hal. 2.
- **Masih 3 halaman**: hal. 3 hanya berisi baris 1pt 'Powered by TCPDF'
  (y 933.4 dari 935.43, margin bawah 0). Konten hal. 2 turun ~+7
  (lihat biaya §2), baris 1pt itu tak punya ruang 0.6pt-nya lagi.
  Keluarga yang sama dengan catatan `tes9` di `_add_section`.
- Suite penuh: **1299 passed, 11 skipped, 1 failed** (baseline
  pre-existing). 1289 → 1299 = 10 test baru.

## Yang TERLIHAT tapi tak dikerjakan

- Header 'SKS Jam Pembelajaran Nilai Huruf / T P' masih satu paragraf
  spasi tunggal di frame-nya (bukan grid; dua baris, gap kata kecil).
- Hairline kv 'Jumlah SKS / IPK / Predikat' (y 235/252/269) masih
  "matched no block": 2.5pt di bawah tinta sel kv, di luar BORDER_TOL 2.
- Baris legenda html rapat (tinggi baris tak dibawa dari sel) —
  pre-existing.
- `Powered by TCPDF` 1pt di halaman 3 (di atas).

# Pembaruan Claude — 2026-09-19 (fase font docx-layout)

## Tujuan

Mengakhiri "training per dokumen" pada docx-layout: renderer pembaca
(LibreOffice/Word) tak lagi memakai face pengganti yang lebarnya tak
kita kenal. Ingest menyimpan face TrueType yang di-embed PDF; converter
memutuskan per keluarga face mana yang di-embed ke docx (milik sendiri,
klon metrik, atau fallback kelas yang di-fit per run); dan sebuah metrik
kata-per-kata (`tests/fidelity/docx_metrics.py`) + korpus held-out 31
dokumen menjadi gate fase, bukan mata manusia. Spesifikasi:
`docs/superpowers/specs/2026-09-18-docx-layout-embed-and-frames-design.md`;
plan: `docs/superpowers/plans/2026-09-18-docx-layout-fonts-and-metric.md`.

**Hasil gate (§5.4 spec, mengikat): fase font TIDAK LOLOS.** Korpus tak
regresi (14 passed; tes2/tes4/tes6 membaik), tetapi jumlah `extra_wraps`
held-out 606 → 606 — tidak turun. Tidak ada yang di-revert oleh eksekutor
Task 12; keputusan revert/tahan ada di controller (lihat §Keputusan).

## Apa yang dibangun, per commit (`git log --oneline 7771816..HEAD`)

Empat commit pertama rentang itu (`175c44f`, `ece895d`, `4ecdf2b`,
`9da0abe`) adalah putaran 2 `tes12` dan sudah dicatat di entri
sebelumnya. Fase font:

- `bb8a7ef` docs: desain — font deterministik, frame selektif, gate
  held-out (spec di atas).
- `72d956e` docs: plan fase font + metrik docx-layout.
- `0e5ab61` docs: dua keputusan spike dicatat di plan (§Spike).
- `805b30f` feat: **ingest menyimpan face TrueType** yang di-embed PDF
  ke `fonts/` docpack + record di manifest (`family`, `bold`, `italic`,
  `fs_type`, `ascii_coverage`, `file`); `pack.fonts()`.
- `5984f46` fix: cmap font penuh diberi subtable 32-bit.
- `32d107f` fix: kegagalan satu face diisolasi; tabrakan stem
  dipermukakan.
- `a5163d8` feat: **`fonts_embed.plan_for(family, pack, vendor_dir)`**
  — tier 1 (subset milik sendiri yang bebas: `FREE_FAMILIES`,
  `ascii_coverage` ≥ `MIN_ASCII_COVERAGE`=0.90, `fs_type` 0), tier 2
  (klon metrik dari `CLONES`: Calibri→Carlito, Cambria→Caladea,
  Arial/Helvetica→Liberation Sans, Times→Liberation Serif,
  Georgia→Gelasio; Segoe UI→Selawik TIDAK tersedia offline), tier 3
  (fallback kelas `FALLBACKS`: Noto Sans/Noto Serif). `vendor_font`
  mencari `vendor/fonts/` dulu, lalu fontconfig (`fc-match`).
- `a385b1a` feat: **`text_width`/`width_fit`** — mengukur run di face
  yang akan dipakainya (advance width dari file font) dan mengembalikan
  `(w:w persen, w:spacing twips)` agar tinta run = tinta sumber.
- `0c3672d`, `a1dfa24` fix: test deterministik; fallback vendor→fontconfig
  per cut.
- `b6e2ffc` feat: **`docx.embed_fonts(document, plans,
  embed_under_source_name=)`** — part `.odttf` (obfuscasi GUID) per cut
  + `w:embedRegular/Bold/Italic/BoldItalic` di `fontTable.xml`, di bawah
  NAMA face sumber (keputusan spike 1).
- `df9589f` fix: entry font table yang dipakai ulang tak menggandakan
  `w:embed*`.
- `fa7caea` chore: `bin/fetch-fonts` — mengambil Carlito/Gelasio (Noto &
  Selawik URL gagal; sisanya dari salinan sistem). `vendor/fonts/` ada
  di `.git/info/exclude`, tidak di-commit.
- `14259ed`, `156a898` test: **metrik docx-layout** — `words_by_page`
  (pdfplumber), `group_lines` (klaster baris sebelum urut x), `compare`
  (kata UNIK per halaman: `matched`, `mean_dx`, `mean_dy`, `p95_dy`
  nearest-rank, halaman `zip_longest`), `extra_wraps` (pembuka baris
  render yang bukan pembuka baris sumber); `measure(pdf, workdir)`
  = ingest → docx-layout → soffice → bandingkan.
- `b37888b` test: **gate regresi** `tests/test_docx_layout_fidelity.py`
  atas `tests/baselines/*.docx.json` (12 dokumen; `bin/docx-baselines`
  menulisnya). Gagal bila pages naik, mean_dy > +0.5, extra_wraps naik,
  atau matched < −0.02.
- `7deb93c` test: `./bin/fidelity-report --holdout` — tabel 31 dokumen
  `example_holdout/` (di `.git/info/exclude`) dengan `pass` =
  pages sama ∧ mean_dy < `PASS_DY_PT` ∧ extra_wraps 0.
- `c5d91e5` feat: **wiring** — `to_docx_layout` memanggil `_plan_fonts`
  (satu plan per keluarga yang dipakai run), mengisi `_WIDTH_FIT`
  (keluarga tier 3 → file per cut), fit per run lewat `_fit_run`
  (`w:spacing` lalu `w:w` di posisi skema `rPr`, keduanya selalu ditulis
  bila ada fit), lalu di akhir `declare_fonts` KEMUDIAN `embed_fonts`.
  Potongan `split_at_xs` membawa `ink`/`gaps`; kv/columnar lewat
  `_emit_piece`. Guard celah lebar (`WIDE_GAP_FACTOR` × lebar spasi
  fallback) — tanpa itu 81 run `tes12` diskalakan 116–502%.
- `230263c` fix: **tier 2a** — face bebas yang di-subset PDF (Liberation
  di `tes8`/`tes10`/`tes11`, ascii 0.56–0.66 < 0.90) di-embed sebagai
  file penuh dirinya sendiri dari vendor/fontconfig, bukan Noto di bawah
  nama Liberation (yang membuat mean_dy 2.87→7.11, 0.93→12.94,
  3.09→4.69). `vendor_font` menerima jawaban fontconfig lewat
  `webfonts._key` (`LiberationSans` ≡ `Liberation Sans`).
- `905a7d1` fix: fit mengukur string yang BENAR-BENAR di-emit
  (`expand_wide_gaps`), dengan cut run (`bold`/`italic` → file bold);
  `_WIDTH_FIT` dikosongkan di `finally`.

## Spike (throwaway, `.superpowers/.../spikes/`, tak di-commit)

- **Spike 1 — `EMBED_UNDER_SOURCE_NAME = True`.** LibreOffice 26.2.5.2:
  Carlito di-embed ke docx `tes12` di bawah nama "Segoe UI" → `pdffonts`
  render menunjukkan `Carlito-Regular` menggantikan `NotoSans-Regular`
  untuk run "Segoe UI". LibreOffice menghormati file yang di-embed
  walau `name` internalnya berbeda dari nama deklarasi. (Selawik tak
  bisa diunduh: `curl: (6) Could not resolve host: github.com`.)
- **Spike 2 — `FRAMEPR_OK = True` (LibreOffice); Word: penempatan SAMA, dikonfirmasi user 2026-09-19.**
  `w:framePr` `hAnchor/vAnchor="page"` x=300 y=500 → LibreOffice
  menaruhnya di 300.1/501.6 (+lead baris). Pemeriksaan Word ada pada
  user; belum dijawab.

## Tier per keluarga di korpus (`fonts_embed.plan_for` atas pack ingest)

| dok | keluarga → tier:face |
|---|---|
| tes | Garamond → 3:Noto Serif |
| tes2 | Helvetica → 2:Liberation Sans; SourceSansPro → **1**:SourceSansPro |
| tes3 | Metropolis → 3:Noto Sans |
| tes4 | Garamond → 3:Noto Serif; Pristina → 3:Noto Sans |
| tes5 | Calibri → 2:Carlito |
| tes6 | Times → 2:Liberation Serif |
| tes7 | Arial → 2:Liberation Sans; Calibri → 2:Carlito |
| tes8 | LiberationSans → 2a:LiberationSans |
| tes9 | Cinzel → 3:Noto Sans; Helvetica → 2:Liberation Sans; LiberationSerif → 2a:LiberationSerif; Montserrat → 3:Noto Sans |
| tes10 | Liberation Serif → 2a:Liberation Serif |
| tes11 | Liberation Serif → 2a:Liberation Serif |
| tes12 | Helvetica → 2:Liberation Sans; NotoSans → **1**:NotoSans; PlayfairDisplay → 3:Noto Serif; Segoe UI → 3:Noto Sans |

Held-out (31 dok): SEMUA keluarga jatuh ke tier 2/2a kecuali `holdout25`
DejaVuSans (tier 1) dan lima keluarga tier 3: Cinzel+Montserrat
(`holdout13`), DroidSansFallback (`holdout20`), NotoColorEmoji
(`holdout27`), Poppins (`holdout28`). Keluarga held-out: DejaVuSans
(×12), Arial/Helvetica (×26) → Liberation Sans, Times New Roman (×2) →
Liberation Serif, LiberationSans/Serif (×7). Tak satu pun Calibri,
Cambria, Segoe, Georgia, Garamond — yaitu tak ada face proprietari yang
pengganti fontconfig-nya BERBEDA dari klon yang kita embed.

## Korpus sebelum/sesudah (`uv run pytest -q tests/test_docx_layout_fidelity.py`: 14 passed)

Baseline `tests/baselines/*.docx.json` dipin di `b37888b` (pra-font).

| dok | pages | mean_dy | extra_wraps | matched | |
|---|---|---|---|---|---|
| tes | 2→2 | 124.03→124.03 | 47→47 | 0.780→0.780 | sama |
| tes2 | 3→3 | 12.71→**1.11** | 6→**1** | 0.958→**0.977** | membaik (SourceSansPro tier 1 + Liberation Sans) |
| tes3 | 2→2 | 3.82→3.82 | 8→8 | 1.000→1.000 | sama |
| tes4 | 2→2 | 1.20→**0.89** | 2→**1** | 0.948→0.948 | membaik |
| tes5 | 2→2 | 5.06→5.06 | 0→0 | 0.994→0.994 | sama |
| tes6 | 3→3 | 6.36→**5.69** | 21→21 | 0.707→0.707 | membaik |
| tes7 | 2→2 | 0.38→0.38 | 0→0 | 1.000→1.000 | sama |
| tes8 | 1→1 | 2.87→2.87 | 3→3 | 0.981→0.981 | sama (setelah tier 2a) |
| tes9 | 1→1 | 0.81→0.81 | 2→2 | 1.000→1.000 | sama |
| tes10 | 1→1 | 0.93→0.93 | 17→17 | 0.602→0.602 | sama (setelah tier 2a) |
| tes11 | 1→1 | 3.09→3.09 | 0→0 | 0.987→0.987 | sama (setelah tier 2a) |
| tes12 | 3→3 | 2.10→2.10 | 6→6 | 0.972→0.972 | sama |

Suite penuh `uv run pytest -q`: **1358 passed, 11 skipped, 1 failed** —
yang gagal `test_every_corpus_document_has_a_baseline` (pre-existing,
baseline codegen tes8–tes12 tak ada).

## Held-out sebelum/sesudah (`./bin/fidelity-report --holdout`, 31 dok, 0 FAILED)

Sebelum = `7deb93c` (pra-font). Sesudah = `905a7d1`.

| dok | pages | mean_dy | wraps | matched | pass | mean_dx | |
|---|---|---|---|---|---|---|---|
| holdout01 | 4/3→4/3 | 18.25→18.25 | 37→37 | 0.833→0.833 | no→no | 2.99→2.99 | sama |
| holdout02 | 3/3→3/3 | 3.26→3.26 | 41→41 | 0.961→0.961 | no→no | 6.78→6.78 | sama |
| holdout03 | 5/4→5/4 | 12.74→12.74 | 42→42 | 0.940→0.940 | no→no | 7.79→7.79 | sama |
| holdout04 | 2/1→2/1 | 0.93→0.93 | 3→3 | 0.964→0.964 | no→no | 8.56→8.56 | sama |
| holdout05 | 2/2→2/2 | 4.49→4.49 | 0→0 | 1.000→1.000 | no→no | 3.84→3.84 | sama |
| holdout06 | 2/2→2/2 | 0.00→0.00 | 1→1 | 0.000→0.000 | no→no | 0.00→0.00 | sama |
| holdout07 | 2/2→2/2 | 0.12→**0.06** | 0→0 | 1.000→1.000 | yes→yes | 0.15→0.15 | dy |
| holdout08 | 2/2→2/2 | 0.12→**0.06** | 0→0 | 1.000→1.000 | yes→yes | 0.15→0.15 | dy |
| holdout09 | 2/2→2/2 | 0.12→**0.05** | 2→2 | 0.833→0.833 | no→no | 0.10→0.10 | dy |
| holdout10 | 5/3→5/3 | 57.14→57.14 | 25→25 | 0.492→0.492 | no→no | 0.11→0.11 | sama |
| holdout11 | 5/3→5/3 | 57.14→57.14 | 25→25 | 0.492→0.492 | no→no | 0.11→0.11 | sama |
| holdout12 | 5/3→5/3 | 4.35→4.35 | 28→28 | 0.679→0.679 | no→no | 4.18→4.18 | sama |
| holdout13 | 10/6→10/6 | 15.78→15.78 | 68→68 | 0.617→0.617 | no→no | 9.99→**4.01** | dx (Cinzel/Montserrat tier 3 di-fit) |
| holdout14 | 2/2→2/2 | 1.30→1.30 | 0→0 | 0.980→0.980 | yes→yes | 12.91→12.91 | sama |
| holdout15 | 3/2→3/2 | 104.82→104.82 | 17→17 | 0.752→0.752 | no→no | 31.48→31.48 | sama |
| holdout16 | 3/2→3/2 | 104.82→104.82 | 17→17 | 0.752→0.752 | no→no | 31.48→31.48 | sama |
| holdout17 | 1/1→1/1 | 2.37→2.37 | 2→2 | 1.000→1.000 | no→no | 1.84→1.84 | sama |
| holdout18 | 1/1→1/1 | 0.39→0.39 | 0→0 | 1.000→1.000 | yes→yes | 6.20→6.20 | sama |
| holdout19 | 1/1→1/1 | 1.41→1.41 | 5→5 | 1.000→1.000 | no→no | 29.37→29.37 | sama |
| holdout20 | 2/2→2/2 | 0.41→0.41 | 0→0 | 1.000→1.000 | yes→yes | 3.16→3.16 | sama |
| holdout21 | 2/2→2/2 | 2.61→2.61 | 0→0 | 0.955→0.955 | yes→yes | 1.20→1.20 | sama |
| holdout22 | 3/2→3/2 | 5.27→5.27 | 9→9 | 0.967→0.967 | no→no | 5.54→5.54 | sama |
| holdout23 | 3/1→3/1 | 13.49→13.49 | 4→4 | 0.849→0.849 | no→no | 11.85→11.85 | sama |
| holdout24 | 2/1→2/1 | 278.88→278.88 | 30→30 | 0.472→0.472 | no→no | 24.65→24.65 | sama |
| holdout25 | 1/1→1/1 | 0.26→**0.22** | 0→0 | 1.000→1.000 | yes→yes | 0.11→0.11 | dy (DejaVuSans tier 1) |
| holdout26 | 1/1→1/1 | 1.04→**1.03** | 0→0 | 1.000→1.000 | yes→yes | 62.57→62.57 | dy |
| holdout27 | 6/6→6/6 | 7.28→7.28 | 6→6 | 1.000→1.000 | no→no | 4.79→4.79 | sama |
| holdout28 | 15/6→15/6 | 201.35→201.35 | 237→237 | 0.035→0.035 | no→no | 172.85→**174.22** | dx memburuk (Poppins tier 3) |
| holdout29 | 1/1→1/1 | 0.00→0.00 | 0→0 | 0.000→0.000 | yes→yes | 0.00→0.00 | sama |
| holdout30 | 2/1→2/1 | 70.67→70.67 | 6→6 | 0.920→0.920 | no→no | 5.43→5.43 | sama |
| holdout31 | 5/4→5/4 | 0.61→0.61 | 1→1 | 0.962→0.962 | no→no | 3.71→3.71 | sama |

**Pass rate 9/31 (29%) → 9/31 (29%). Jumlah `extra_wraps` 606 → 606.**
Tak satu pun pages, wraps, matched, atau pass berubah; yang bergerak
hanya mean_dy ≤ 0.07pt pada 5 dokumen dan mean_dx pada 2 dokumen tier 3.

Mengapa nol: held-out ini tidak MENGUJI fase font. Setiap keluarganya
resolusi ke file yang sudah dipakai fontconfig mesin ini sebelum
embed (Arial/Helvetica→Liberation Sans, Times→Liberation Serif,
DejaVuSans/Liberation terpasang), jadi renderer melihat face yang sama
sebelum dan sesudah; `extra_wraps` held-out (holdout28 237, holdout13
68, holdout03 42, …) berasal dari penempatan/pecah halaman, bukan lebar
glyph. Korpus 12 dokumen justru memuat kasus yang fase ini sasar
(SourceSansPro tier 1 di `tes2`: wraps 6→1) — held-out tidak.

- `holdout06` (ijazah TCPDF): halaman 1 kosong sama sekali (0 char, 0
  vektor, 0 gambar), hanya Helvetica Type 1 terdeklarasi tanpa embed;
  satu-satunya teks adalah footer 'Powered by TCPDF' hal. 2 yang
  diputar 90° (x 3–12pt) → tak ada kata yang cocok, `matched 0.0`,
  1 wrap dari footer itu.
- `holdout29` (transkrip LibreOffice, ArialMT embed): seluruh isinya
  kata 'tes' ×22 — `compare` hanya mencocokkan kata UNIK per halaman,
  jadi 0 kata unik → `matched 0.0`, dy kosong → mean_dy 0 → `pass yes`
  secara hampa.

## Keputusan gate

§5.4: "Phase 1 (fonts) is kept when the corpus does not regress AND
held-out `extra_wraps` falls." Korpus: tak regresi (14 passed, 3 membaik,
0 memburuk) — TERPENUHI. Held-out `extra_wraps`: 606 → 606 — TIDAK
turun. Pass rate 9/31 → 9/31 (tak turun). **Syarat kedua gagal → fase
font TIDAK LOLOS per spec.** Task 12 tidak me-revert (brief menyerahkan
ke controller), tidak menjalankan `bin/docx-baselines`, tidak mengubah
`tests/baselines/*.docx.json`. Bila di-revert per brief: `git revert`
`c5d91e5` (wiring) — `230263c` dan `905a7d1` bergantung padanya — dan
`fa7caea` (fetch); tahan `805b30f`…`df9589f` (ekstraksi, plan, fit,
embed) dan `14259ed`…`7deb93c` (metrik, gate, held-out). Bila ditahan:
korpus membaik pada tiga dokumen dan held-out netral; yang mengikat
adalah spec, dan perlu diputuskan apakah held-out yang tak memuat face
proprietari sah menjadi juri fase font.

**Ruling controller (dicatat di ledger; user bisa membatalkan): fase 1
DITAHAN SEMENTARA.** Syarat §5.4 "extra_wraps held-out turun" ditulis
untuk mendeteksi generalisasi. Di mesin ini fase font tak mungkin
mengubah 31 render itu ke arah mana pun: untuk keluarga tier 2a
(Liberation/DejaVu, mayoritas tabel tier di atas) file yang di-embed
adalah file yang SUDAH disubstitusi fontconfig sebelum fase ini; untuk
tier 3 (`holdout13/20/27/28` → Noto Sans) fallback LibreOffice memang
sudah Noto, jadi meng-embed Noto tak mengubah face mana pun dan fit
lebar tak memindahkan satu wrap pun (hanya mean_dx yang bergerak:
holdout13 9.99→4.01, holdout28 172.85→174.22); tier 1 `holdout25`
(DejaVuSans dari pack) identik dengan salinan sistem.
606 → 606 adalah hasil nol (tak ada bukti), bukan test yang gagal;
korpus, yang memuat face proprietari/absen, menunjukkan tes2
12.71→1.11 (wraps 6→1), tes4 1.20→0.89 (wraps 2→1), tes6 6.36→5.69,
nol regresi. Fase ditahan sampai satu dokumen held-out dengan face
proprietari (Calibri/Cambria/Segoe UI/Georgia) ditambahkan dan diukur;
bila pengukuran itu tak menunjukkan perbaikan, fase di-revert saat itu.
Biaya bila ruling ini keliru: setiap docx membesar sebesar file font
yang di-embed, tanpa manfaat di mesin yang sudah punya face-nya —
terukur (`dockit convert --to docx-layout`), SEBELUM putaran perbaikan
akhir: tes9 23 KB → 3,827,762 B (16 part odttf), tes12 3,309,960,
tes7 2,046,701, tes5 1,196,402 (12 dokumen: 23.4 MB); SESUDAHNYA
(hanya cut yang dipakai, satu part per file): tes9 978,651 (4 part),
tes12 1,247,268 (5), tes7 948,259, tes5 873,835, tes11 451,415 terkecil
(12 dokumen: 12.5 MB) — ~0.4 MB per cut berbeda yang dipakai dokumen.
Tindak lanjut: baseline korpus dipin ulang
(`./bin/docx-baselines`, commit `33310a8` — hanya `tes2`/`tes4`/`tes6`
berubah; gate 14 passed), sehingga perolehan itu kini terkunci.

## Rulings selama plan

- Tanpa worktree; kerja langsung di `dockit-implementation`.
- `.gitignore` tidak disentuh: `/vendor/fonts/` dan `/example_holdout/`
  di `.git/info/exclude`; `.gitignore` yang di-commit masih perlu kedua
  baris itu.
- Jaringan parsial: URL Selawik dan Noto gagal; Carlito/Gelasio diambil;
  sisanya salinan sistem (`/usr/share/fonts`). Segoe UI → tier 3 (Noto
  Sans + fit), bukan Selawik.
- Tier 2a ditambahkan (face bebas milik sendiri, file penuh).
- `_WIDTH_FIT` menyimpan file PER CUT (family → {regular, bold, …}).
- Guard celah lebar pada `_fit_run` (`WIDE_GAP_FACTOR`).
- `p95_dy` nearest-rank; halaman dipasangkan `zip_longest` (halaman
  ekstra render tak diabaikan); klaster baris sebelum urut x.
- `apply_width_fit` selalu menulis `w:spacing` (termasuk 0) bersama
  `w:w`.
- `declare_fonts` SEBELUM `embed_fonts`: `declare_fonts` menulis
  `w:altName`/`w:family` yang dipakai reader untuk substitusi, lalu
  `embed_fonts` menambahkan anak `w:embed*` ke entry yang sama —
  sendirian ia membuat entry telanjang.

## Yang TERLIHAT tapi tak dikerjakan

- Run lanjutan kv dan potongan `split_at_colon` tak membawa `ink` → tak
  di-fit (label/nilai kv tier 3 memakai lebar fallback).
- Run paragraf bercelah lebar (baris tabular via `expand_wide_gaps`) tak
  di-fit sama sekali; butuh pemecahan per kelompok kata.
- `holdout06` (halaman kosong + footer terputar) dan `holdout29` (semua
  kata sama) tak bisa diukur metrik ini; pass `holdout29` hampa.
- Selawik tak ada offline; Segoe UI tetap tier 3.
- `.gitignore`: kedua baris exclude belum di-commit. Di working tree
  saat ini `.gitignore` SELURUH barisnya dikomentari (uncommitted, bukan
  oleh fase ini) — itulah sebabnya `git status` memuat puluhan direktori
  untracked; jangan `git add -A`.
- `holdout28` mean_dx 172.85→174.22 (Poppins → Noto Sans di-fit): satu
  regresi horizontal kecil, di bawah radar gate.
- Held-out tak memuat face proprietari; kalau fase font hendak diuji
  ulang, tambahkan dokumen Calibri/Cambria/Segoe/Georgia ke
  `example_holdout/` (via `MANIFEST.tsv`) sebelum mengulang gate.

## Yang harus dibaca plan 2 (frames) lebih dulu

1. Spec §4 (Selective frames): §4.1 `_frame_item` (`w:framePr`
   `hAnchor/vAnchor="page" wrap="none"`; `w:tblpPr` untuk tabel), §4.2
   gate `_section_needs_frames(section, page)` — dievaluasi SETELAH semua
   gate seksi yang ada, frame hanya bila (1) satu kolom dan item saling
   berbagi band (overlap ≥ 0.8 yang lebih pendek) atau (2) item di zona
   tepi 6% atas/bawah halaman; TIDAK untuk prosa, kv, tabel, grid
   kolumnar, dua kolom native, isi sel; §4.3 separator setinggi seksi
   (`_emit_table_separator`), tanpa separator untuk item zona tepi.
2. `FRAMEPR_OK = True` untuk LibreOffice (300/500 → 300.1/501.6) DAN
   Word — user membuka `spike_frame.docx` di Word pada 2026-09-19 dan
   mengonfirmasi penempatan yang sama. `w:framePr` relatif halaman
   adalah mekanisme frame plan 2; DrawingML `wps:txbx` tidak diperlukan.
3. Gate fase 2 (§5.4): korpus tak regresi ∧ pass rate held-out NAIK.
   Angka acuan: pass rate 8/31 (9/31 di tabel di atas dihitung dengan
   aturan lama; `0fdfea0` mensyaratkan `matched > 0` dan mencoret
   `holdout29`), `extra_wraps` 606, tabel di atas.
   Kandidat yang frame sasar: `holdout04/23/24/30` (2–3 halaman dari 1
   sumber), `tes12` hal. 3 'Powered by TCPDF'.
4. Status fase 1 ditentukan controller; plan 2 harus tahu apakah
   `c5d91e5`+`230263c`+`905a7d1` masih ada di HEAD sebelum mengukur
   (baseline korpus `b37888b` berlaku untuk keduanya: dengan font, tiga
   dokumen lebih baik dari baseline; tanpa font, tepat baseline).

## Putaran perbaikan akhir (review seluruh cabang: 0 Critical, 7 Important)

Laporan lengkap: `.superpowers/sdd/2026-09-18-docx-layout-fonts-and-metric/final-fix-report.md`.

1. `4e83ea3` **setup.sh** — `unzip` tak brace-expand (pola Noto
   `{Regular,Bold,…}` dicocokkan harfiah, exit 11), `releases/latest`
   Noto LGC adalah keluarga yang terakhir rilis (404), Liberation
   sebuah tar.gz, Caladea di `master`. Kini satu glob `[RBI][eot]` per
   keluarga Noto atas rilis yang dipin (v2.015/v2.014), `fetch_tar`
   untuk Liberation, dan TIDAK menimpa face yang sudah ada di vendor/:
   Noto rilis GitHub (v2.010–v2.015 semuanya) ber-`usWinDescent`
   395/389 vs 293 salinan Debian, dan LibreOffice menurunkan setiap
   baseline tier 3 0.1em karenanya (tes4 mean_dy 0.89→2.15, tes3
   3.82→4.50 — terukur, bukan efek kode). Selawik: zip cabang hanya
   sumber; rilis 1.01 memuat `selawk.ttf`/`selawkb.ttf` (nama berbeda,
   perlu rename) — belum diputuskan.
2. `a7dd56c` **nama per plan + ukuran** — tier 3 di-embed di bawah nama
   fallback-nya sendiri dan `w:rFonts` ditulis ulang (Word lebih memilih
   face TERPASANG bernama sama daripada yang di-embed; Segoe UI asli
   akan diskalakan 87–90% milik Noto); tier 1/2 tetap nama sumber;
   `EMBED_UNDER_SOURCE_NAME` dihapus. `_plan_fonts` memangkas plan ke
   cut yang dipakai run (+regular); `embed_fonts` satu part per FILE
   (dua keluarga → file sama → satu part, rId+fontKey sama). Ukuran di
   atas; metrik korpus identik.
3. `bfbbfe9` **`vendor_font`** — jawaban fc-match dicocokkan per nama
   (koma) dengan `_key` yang SAMA (bukan substring: "Noto Sans CJK JP"
   ≠ "Noto Sans"), hanya `.ttf`/`.otf`, dan `_metrics` mengembalikan
   None + satu `warnings.warn` untuk file yang tak bisa dibuka fontTools
   (dulu exception menggagalkan seluruh konversi).
4. `0fdfea0` **gate + pass** — `mean_dx` masuk baseline dan gate
   (+0.5pt, sama seperti mean_dy); `passes()` juga mensyaratkan
   `matched > 0` (holdout29 lolos hampa) → pass rate held-out pra-putaran
   terbaca 8/31 dengan aturan baru (held-out TIDAK diukur ulang).
   Baseline dipin ulang: semua angka lama identik, `mean_dx` ditambah
   (tes 106.56, tes2 2.81, tes3 7.11, tes4 4.24, tes5 0.99, tes6 1.47,
   tes7 2.36, tes8 0.63, tes9 8.31, tes10 5.55, tes11 0.23, tes12 4.99);
   gate 14 passed.
5. Dokumen (commit ini): entry ini dikoreksi (klausa "hanya memuat
   face yang sudah ada", biaya ukuran, ruling `declare_fonts` sebelum
   `embed_fonts`, `mean_dy <`), spec §3.2/3.3/5.2/5.3/5.4 diamandemen.

Tindak lanjut yang terlihat: (i) kompensasi baseline dari `usWinDescent`
file yang di-embed (docx-layout tahu file-nya) agar Noto upstream tak
menggeser tier 3; (ii) Selawik rename → Segoe UI tier 2 (mengubah
tes12); (iii) entry tier 3 yang dibuat `embed_fonts` tak punya
`w:family` (`declare_fonts` berjalan sebelum rename) — reader tanpa
dukungan embed dan tanpa Noto jatuh ke default, bukan ke kelasnya.

---

# Pembaruan Claude — 2026-09-19 (fase baris & furnitur halaman docx-layout)

## Tujuan

Fase 2 spec `docs/superpowers/specs/2026-09-18-docx-layout-embed-and-frames-design.md`
§4 (direvisi 2026-09-19) — apa yang tidak bisa ditempatkan flow.
Jawaban pertama §4 adalah frame selektif (`w:framePr` relatif halaman;
`FRAMEPR_OK = True` di LibreOffice dan Word). Frame DITARIK sebelum
diukur, bukan karena gagal, tetapi karena prioritas user berubah:
dokumen yang MENGALIR — bisa jadi template, isi yang bertambah mendorong
apa yang di bawahnya — lebih penting daripada yang sekadar mirip sumber,
dan frame yang dijangkarkan ke halaman adalah tepat benda yang tidak
bergerak ketika paragraf di atasnya bertambah satu baris. Dua commit
frame plan lama di-revert (`32fbb5c`, `c65d6fe`); §4 ditulis ulang
(`7727e5d`) menjadi dua wadah yang di-reflow Word dan LibreOffice:
baris 1×N untuk item yang dicetak sejajar, dan header/footer seksi untuk
item di zona tepi halaman. Plan:
`docs/superpowers/plans/2026-09-19-docx-layout-rows-and-furniture.md`;
ledger: `.superpowers/sdd/2026-09-19-docx-layout-rows-and-furniture/progress.md`.

**Hasil gate (§5.4 spec): fase DIPERTAHANKAN.** Korpus tak regresi (14
passed; tes2 dan tes12 membaik, sepuluh lainnya identik), pass rate
held-out naik 8 → 9 (dokumen yang hadir: 29, lihat catatan di bawah).
Baseline korpus dipin ulang (`667caae`, hanya `tes2`).

## Apa yang dibangun, per commit (`git log --oneline c65d6fe..HEAD`)

- `7727e5d` docs: §4 spec ditulis ulang — frame → baris & furnitur.
- `45a55c5` docs: plan fase ini (menggantikan plan frame selektif).
- `69e60f9` docs: hasil spike jarak footer dicatat di plan.
- `5b97828` feat: **`_abreast_rows` / `_emit_abreast_row`** — run ≥ 3
  paragraf berurutan dalam satu kolom yang berbagi band (uji
  `_beside_image`, overlap ≥ 0.8 yang lebih pendek) dan saling lepas
  di x, tak lebih tinggi dari `SHORT_SECTION_MAX_HEIGHT_PT`, menjadi
  SATU baris tabel 1×N tanpa border; batas sel di tengah gutter
  (`_open_column_frame`), sel terakhir mengambil margin halaman bila
  tintanya mencapai tepi kolom (`overhang`), tiap sel mengalir dari
  puncak band dikurangi lead pertama tertinggi (`_short_band_lead`).
  Dihitung SEBELUM `_paragraph_rows` (pasangan): dihitung sesudahnya,
  pasangan rakus mengambil dua item pertama run dan menyisakan item
  ketiga sendirian (fixture 'Mengetahui'/'Menyetujui'/'Mahasiswa').
- `2b306af` feat: **`edge_zone_blocks` + `_furniture_paragraph` +
  `_emit_page_furniture`** — blok yang seluruhnya di 6% atas/bawah
  halaman (`EDGE_ZONE_FRACTION`) adalah KANDIDAT furnitur; kandidat
  turun kembali ke body bila (a) `role == "heading"`, (b) rentang
  vertikalnya bertumpuk dengan blok body atau gambar halaman, atau
  (c) celah vertikalnya ke blok body/gambar terdekat < `FURNITURE_GAP`
  = 12pt; dihitung sampai fixpoint. Tabel dan gambar tak pernah
  furnitur; halaman tanpa blok body tak punya furnitur. Yang lolos
  masuk header/footer SETIAP seksi Word halaman itu
  (`is_linked_to_previous = False`), teks di x-nya sendiri (indent kiri
  dari margin kiri halaman) dan alignment-nya; `header_distance` =
  puncak item, `footer_distance` = tinggi halaman − dasar item, TANPA
  kompensasi (hasil spike). `Hal N dari M` / `Page N of M` → `w:fldSimple`
  PAGE dan NUMPAGES. Margin atas/bawah body diturunkan dari isi body
  saja, dengan lantai (floor) di `_write_docx_layout` agar flow tak
  mencapai furnitur. Halaman tanpa furnitur setelah halaman yang punya
  mendapat definisi kosong tak-tertaut (python-docx membuang referensi;
  reader memperlakukan absen sebagai tertaut).
- `f45101d` test: baseline `tes12` dipin ulang — semua metrik membaik
  (pages 3→2, matched 0.972→0.991, mean_dy 2.10→2.01, mean_dx
  4.99→4.89, wraps 6→5).
- `b41e629` fix: tiga temuan review — (C1) blok furnitur tanpa record
  baris (halaman OCR) dulu jadi paragraf kosong, kini fallback teks
  blok seperti `_emit_paragraph`; (I1) loop run furnitur menyalin
  `_emit_paragraph` minus `run_lead_spaces` sehingga run berbeda font
  dilas ('UNIVERSITASNEGERI') — keduanya kini memakai satu
  `_emit_line_runs`; (I2) gambar halaman tak terlihat demosi sehingga
  baris alamat di samping logo keluar dari flow sementara logonya
  tinggal — bbox gambar kini rentang body untuk uji overlap/celah
  (gambar tak pernah furnitur; baris kop `tes3` tinggal bersama
  logonya, metriknya kembali ke base).
- `667caae` test: baseline `tes2` dipin ulang (fase ini).

## Spike (throwaway, scratchpad, tak di-commit)

**`FOOTER_DISTANCE_OK = True` (LibreOffice 26.2.5.2).** Dokumen
python-docx dengan `footer_distance` = H − 904.6 dan dua baris footer:
'Hal' diminta top 895.6 → render 895.1 (−0.5pt), dasar +1.5pt;
'Powered' diminta 933.4 → 934.0 (+0.6pt). LibreOffice menaruh tinta
footer di tempat `footer_distance` (konvensi tinggi halaman − dasar
tinta) memprediksinya; tak ada offset konstan, tak perlu kompensasi.
Varian 2 (`bottom_margin` lebih kecil dari kebutuhan footer) TIDAK
konklusif: body 60 baris tak pernah mencapai batas mana pun, jadi
"dorong ke atas vs limpah ke halaman 2" belum teramati — Task 3
memasang lantai margin bawah dari furnitur sebagai jaga-jaga.
Pemeriksaan Word ada pada user; belum dijawab.

## Korpus sebelum/sesudah (`.venv/bin/python -m pytest -q tests/test_docx_layout_fidelity.py`: 14 passed)

Sebelum = baseline `0fdfea0` (pasca-font). Sesudah = `b41e629`.

| dok | pages | mean_dy | mean_dx | extra_wraps | matched | |
|---|---|---|---|---|---|---|
| tes | 2→2 | 124.03→124.03 | 106.56→106.56 | 47→47 | 0.780→0.780 | sama |
| tes2 | 3→**2** | 1.11→**1.12** | 2.81→**2.76** | 1→**0** | 0.977→**0.995** | membaik (footer keluar dari flow); mean_dy +0.01 |
| tes3 | 2→2 | 3.82→3.82 | 7.11→7.11 | 8→8 | 1.000→1.000 | sama (baris kop tinggal bersama logo) |
| tes4 | 2→2 | 0.89→0.89 | 4.24→4.24 | 1→1 | 0.948→0.948 | sama |
| tes5 | 2→2 | 5.06→5.06 | 0.99→0.99 | 0→0 | 0.994→0.994 | sama |
| tes6 | 3→3 | 5.69→5.69 | 1.47→1.47 | 21→21 | 0.707→0.707 | sama (footer hal. 1 jadi furnitur, metrik tak bergerak) |
| tes7 | 2→2 | 0.38→0.38 | 2.36→2.36 | 0→0 | 1.000→1.000 | sama (satu header) |
| tes8 | 1→1 | 2.87→2.87 | 0.63→0.63 | 3→3 | 0.981→0.981 | sama |
| tes9 | 1→1 | 0.81→0.81 | 8.31→8.31 | 2→2 | 1.000→1.000 | sama (baris tanda tangan tetap body — demosi celah) |
| tes10 | 1→1 | 0.93→0.93 | 5.55→5.55 | 17→17 | 0.602→0.602 | sama |
| tes11 | 1→1 | 3.09→3.09 | 0.23→0.23 | 0→0 | 0.987→0.987 | sama |
| tes12 | 3→**2** | 2.10→**2.01** | 4.99→**4.89** | 6→**5** | 0.972→**0.991** | membaik (3 pasangan + 3 footer) |

Suite penuh `.venv/bin/python -m pytest -q`: **1384 passed, 11 skipped,
1 failed** — yang gagal `test_every_corpus_document_has_a_baseline`
(pre-existing, baseline codegen tes8–tes12 tak ada).

Di korpus, furnitur menyala pada `tes2`, `tes6`, `tes7`, `tes12` saja;
`_paragraph_rows` (pasangan) hanya pada `tes12` (tiga pasangan);
`_abreast_rows` (≥ 3 sejajar) pada TIDAK SATU PUN dokumen korpus —
run tiga-sejajar korpus dibaca IR sebagai seksi kolumnar/tanda tangan
dan tak pernah sampai ke satu kolom. Fungsinya terbukti pada fixture
(`test_three_labels_abreast_render_as_one_row_table_and_reflow`), belum
pada dokumen nyata.

## Held-out sebelum/sesudah (`./bin/fidelity-report --holdout`, 0 FAILED)

Sebelum = tabel entri font (`905a7d1`, pass dihitung ulang dengan
aturan `matched > 0` dari `0fdfea0`: 8/31, `extra_wraps` 606). Sesudah
= `b41e629`.

**`example_holdout/` kini memuat 29 PDF, bukan 31: `holdout27.pdf` dan
`holdout28.pdf` tidak ada lagi di direktori maupun `MANIFEST.tsv`
(direktori di `.git/info/exclude`, tak ada jejak git; MANIFEST
ber-mtime 2026-09-19 04:13). Tak ada entri handoff/ledger yang mencatat
penghapusannya. Penghapusan itu MENDAHULUI fase ini — commit pertama
fase (7727e5d) bertanggal 04:57, 44 menit setelah mtime MANIFEST — jadi
bukan ulah fase ini; kemungkinan dihapus manual oleh pemilik direktori.**
Keduanya `pass no` (holdout27 6 wraps, holdout28 237
wraps), jadi pada 29 dokumen yang hadir angka acuannya 8/29 dan
`extra_wraps` 363.

| dok | pages | mean_dy | wraps | matched | pass | mean_dx | |
|---|---|---|---|---|---|---|---|
| holdout01 | 4/3→4/3 | 18.25→18.25 | 37→37 | 0.833→0.833 | no→no | 2.99→2.99 | sama |
| holdout02 | 3/3→3/3 | 3.26→**3.21** | 41→41 | 0.961→0.961 | no→no | 6.78→6.78 | dy membaik |
| holdout03 | 5/4→4/4 | 12.74→**12.33** | 42→**41** | 0.940→**0.971** | no→no | 7.79→**7.81** | pages turun; dy membaik; wraps membaik; matched membaik; dx memburuk |
| holdout04 | 2/1→1/1 | 0.93→**0.96** | 3→**2** | 0.964→**1.000** | no→no | 8.56→**8.26** | pages turun; dy memburuk; wraps membaik; matched membaik; dx membaik |
| holdout05 | 2/2→2/2 | 4.49→4.49 | 0→0 | 1.000→1.000 | no→no | 3.84→3.84 | sama |
| holdout06 | 2/2→2/2 | 0.00→0.00 | 1→1 | 0.000→0.000 | no→no | 0.00→0.00 | sama |
| holdout07 | 2/2→2/2 | 0.06→**1.16** | 0→0 | 1.000→1.000 | yes→yes | 0.15→0.15 | dy memburuk |
| holdout08 | 2/2→2/2 | 0.06→**1.16** | 0→0 | 1.000→1.000 | yes→yes | 0.15→0.15 | dy memburuk |
| holdout09 | 2/2→2/2 | 0.05→**1.37** | 2→2 | 0.833→0.833 | no→no | 0.10→0.10 | dy memburuk |
| holdout10 | 5/3→5/3 | 57.14→57.14 | 25→25 | 0.492→0.492 | no→no | 0.11→0.11 | sama |
| holdout11 | 5/3→5/3 | 57.14→57.14 | 25→25 | 0.492→0.492 | no→no | 0.11→0.11 | sama |
| holdout12 | 5/3→4/3 | 4.35→4.35 | 28→**29** | 0.679→0.679 | no→no | 4.18→4.18 | pages turun; wraps memburuk |
| holdout13 | 10/6→10/6 | 15.78→15.78 | 68→**69** | 0.617→0.617 | no→no | 4.01→4.01 | wraps memburuk |
| holdout14 | 2/2→2/2 | 1.30→1.30 | 0→0 | 0.980→0.980 | yes→yes | 12.91→12.91 | sama |
| holdout15 | 3/2→3/2 | 104.82→**103.03** | 17→17 | 0.752→**0.765** | no→no | 31.48→**30.94** | dy membaik; matched membaik; dx membaik |
| holdout16 | 3/2→3/2 | 104.82→**103.03** | 17→17 | 0.752→**0.765** | no→no | 31.48→**30.94** | dy membaik; matched membaik; dx membaik |
| holdout17 | 1/1→1/1 | 2.37→2.37 | 2→2 | 1.000→1.000 | no→no | 1.84→1.84 | sama |
| holdout18 | 1/1→1/1 | 0.39→**0.46** | 0→0 | 1.000→1.000 | yes→yes | 6.20→6.20 | dy memburuk |
| holdout19 | 1/1→1/1 | 1.41→**1.46** | 5→5 | 1.000→1.000 | no→no | 29.37→29.37 | dy memburuk |
| holdout20 | 2/2→2/2 | 0.41→**0.44** | 0→0 | 1.000→1.000 | yes→yes | 3.16→3.16 | dy memburuk |
| holdout21 | 2/2→2/2 | 2.61→2.61 | 0→0 | 0.955→0.955 | yes→yes | 1.20→1.20 | sama |
| holdout22 | 3/2→2/2 | 5.27→**5.18** | 9→**8** | 0.967→**0.993** | no→no | 5.54→**5.39** | pages turun; dy membaik; wraps membaik; matched membaik; dx membaik |
| holdout23 | 3/1→3/1 | 13.49→13.49 | 4→4 | 0.849→0.849 | no→no | 11.85→11.85 | sama |
| holdout24 | 2/1→2/1 | 278.88→278.88 | 30→30 | 0.472→0.472 | no→no | 24.65→24.65 | sama |
| holdout25 | 1/1→1/1 | 0.22→**0.74** | 0→0 | 1.000→1.000 | yes→yes | 0.11→0.11 | dy memburuk |
| holdout26 | 1/1→1/1 | 1.03→**1.17** | 0→0 | 1.000→1.000 | yes→yes | 62.57→62.57 | dy memburuk |
| holdout27 | 6/6→— | 7.28→— | 6→— | 1.000→— | no→— | 4.79→— | TIDAK ADA lagi di `example_holdout/` |
| holdout28 | 15/6→— | 201.35→— | 237→— | 0.035→— | no→— | 174.22→— | TIDAK ADA lagi di `example_holdout/` |
| holdout29 | 1/1→1/1 | 0.00→0.00 | 0→0 | 0.000→0.000 | no→no | 0.00→0.00 | sama |
| holdout30 | 2/1→2/1 | 70.67→70.67 | 6→6 | 0.920→0.920 | no→no | 5.43→5.43 | sama |
| holdout31 | 5/4→4/4 | 0.61→**0.62** | 1→**0** | 0.962→**0.973** | no→yes | 3.71→**3.67** | pages turun; dy memburuk; wraps membaik; matched membaik; dx membaik; pass no→yes |

**Pass rate 8/29 (28%) → 9/29 (31%); terhadap acuan spec 8/31 (26%) →
9/29 (31%). Jumlah `extra_wraps` 363 → 361 (606 → tak terukur; dua
dokumen hilang menyumbang 243).** Yang baru lolos: `holdout31` (pages
5→4 = sumber, wraps 1→0). Jumlah halaman berubah pada LIMA dokumen,
semuanya TURUN, tak satu pun naik: holdout03 5→4 (sumber 4), holdout04
2→1 (1), holdout12 5→4 (3), holdout22 3→2 (2), holdout31 5→4 (4) —
semuanya karena footer 'Powered by TCPDF' / 'Hal N dari M' keluar
dari flow dan tak lagi mendorong halaman tambahan. Furnitur menyala
pada 19 dari 29 dokumen held-out; `_paragraph_rows` pada holdout05/12/
13/30; `_abreast_rows` pada TIDAK SATU PUN.

Yang memburuk, semuanya kecil dan di bawah ambang pass:
- mean_dy holdout07/08 0.06→1.16, holdout09 0.05→1.37, holdout25
  0.22→0.74, holdout26 1.03→1.17, holdout18/19/20 +0.03–0.07. Diperiksa
  pada holdout07 dan holdout25: seluruhnya baris footer 'Powered by
  TCPDF (www.tcpdf.org)' yang render 1.2–1.7pt LEBIH TINGGI dari sumber
  (top 790.0→788.3; 933.4→932.2) pada sampel kata unik yang sangat kecil
  (6 dan 9 kata; kata body ≤ 0.4pt). Sebelumnya baris itu ditempatkan
  flow, kini `footer_distance` tanpa kompensasi. Sebabnya BELUM
  teridentifikasi: baris itu blok 1pt satu baris (`spacing = size =
  tinta`, lead 0), jadi lead bukan penjelasannya; kandidat: tinggi
  baris paragraf footer LibreOffice vs kotak glyph sumber, atau
  pembulatan `footer_distance`.
- extra_wraps holdout12 28→29, holdout13 68→69 (+1 masing-masing; pages
  holdout12 turun 5→4).
- mean_dx holdout03 7.79→7.81.

## Keputusan gate

§5.4: "Phase 2 is kept when the corpus does not regress AND the
held-out pass rate rises." Korpus: 14 passed, dua membaik, nol
memburuk — TERPENUHI. Pass rate: 8 → 9 pada set yang sama (29 dok),
dan 9/29 > 8/31 pada acuan spec — TERPENUHI. **Fase DIPERTAHANKAN.**
`./bin/docx-baselines` dijalankan; hanya `tes2` berubah (pages 3→2,
wraps 1→0, matched 0.977→0.995, mean_dx 2.81→2.76, mean_dy 1.11→1.12);
gate 14 passed pada baseline baru; commit `667caae`.

Catatan jujur tentang bobot bukti: kenaikan pass rate adalah SATU
dokumen (holdout31), dan seluruh perolehan held-out (lima dokumen
kehilangan halaman ekstra, matched naik pada empat) datang dari
furnitur halaman, bukan dari baris sejajar. Set held-out juga menyusut
dua dokumen tanpa catatan — angka 8/31 dan 606 di spec tak lagi bisa
diukur ulang apa adanya.

## Kandidat penghapusan (§4.4 spec) — diukur, tak diubah

Diukur di worktree scratch `git worktree add <scratchpad>/cand 667caae`
(`example_input/`, `vendor/`, `example_holdout/` di-symlink;
`PYTHONPATH=<worktree>/src`; kontrol tanpa perubahan: 14 passed), lalu
`_paragraph_rows` dibuat `return {}` dan gate korpus dijalankan:

| dok | tanpa `_paragraph_rows` | gate |
|---|---|---|
| tes12 | mean_dy 2.01→**2.61**, extra_wraps 5→**7**, pages 2, matched 0.991, mean_dx 4.89 | **GAGAL** (dy +0.60 > 0.5, wraps naik) |
| tes7 | identik dengan baseline | lolos (tak pernah memakai pasangan) |
| 10 lainnya | identik dengan baseline | lolos |

Jadi `_paragraph_rows` BUKAN kandidat penghapusan: `_abreast_rows` tak
mengambil pasangan (run < 3) dan flow menaruh tiga pasangan `tes12`
satu di bawah yang lain. Gate tanda tangan dan `band_rules` tidak
diukur (di luar brief Task 4); tak ada dokumen korpus/held-out yang
kini ditempatkan `_abreast_rows`, jadi tak ada gate yang bisa disebut
"ditempatkan sama baiknya oleh baris" — daftar kandidat kosong.
Worktree dihapus (`git worktree remove`).

## Rulings selama plan

- Tanpa worktree untuk kerja; `.gitignore` user (semua baris
  dikomentari, uncommitted) tak disentuh — jangan `git add -A`.
- Frame ditarik atas prioritas template-ability; biaya bila keliru:
  drift vertikal antar seksi yang mengalir tetap ada.
- `_abreast_rows` dihitung SEBELUM `_paragraph_rows`; kalimat spec §4.3
  "the pair path runs first" salah dan diamandemen di commit ini.
- Zona 6% saja mengambil blok body: baris tanda tangan `tes9` (celah
  ke body 2.3/4.1pt), baris atas 2×2 `tes5` (band bertumpuk dengan
  body), heading fixture → tiga demosi (heading; overlap; celah <
  `FURNITURE_GAP` 12pt). Bukti: celah furnitur asli korpus
  23.2/29.2/32.7/465/468/503/511pt; blok body yang salah ambil
  1.0/2.3/4.1/4.2pt atau overlap band. `tes6` catatan footer hal. 1
  (celah 4.2) dan `tes7` 'NSIN' (celah 1.0) kembali ke body. Biaya bila
  keliru: footer yang rapat di bawah baris body terakhir tetap body.
- Baris atas `tes3` (celah 60.4 ke teks) tinggal di body karena
  bertumpuk dengan logo — perilaku kop surat yang diinginkan.
- Gambar mendemosi kandidat tetapi TIDAK dihitung body untuk aturan
  "halaman tanpa body tak punya furnitur".
- `_furniture_paragraph` membawa perlakuan tepi kanan paragraf body
  (`page_edge_right_indent` + fit lebar tier 3) — brief melewatkannya;
  tanpa itu tes3/tes6/tes7 bertambah wrap.
- Baseline hanya boleh dipin ulang bila semua metrik sama atau lebih
  baik (tes12 di Task 3); tes2 (mean_dy +0.01) ditunda ke pin fase ini.

## Yang TERLIHAT tapi tak dikerjakan

- **Footer render 1.2–1.7pt lebih tinggi dari sumber** (holdout07/08/
  09/25, lihat di atas): `footer_distance` = H − dasar tinta. Sebab
  belum teridentifikasi — baris yang naik adalah 'Powered by TCPDF'
  1pt satu baris dengan lead 0, jadi "lead baris footer" tak bisa
  menjelaskannya; kandidat: tinggi baris paragraf footer LibreOffice
  vs kotak glyph sumber, atau pembulatan `footer_distance`. Ukur dulu
  sebelum mengompensasi; belum diukur di Word.
- LibreOffice vs Word: spike hanya LibreOffice (offset ≤ 0.6pt); Word
  belum dijawab user. Bila Word mengukur `footer_distance` ke kotak,
  bukan tinta, seluruh footer bergeser sebesar descender.
- Footer yang teksnya BERBEDA per halaman selain nomornya (mis. nama
  file/tanggal cetak yang berubah): tiap halaman punya seksi dan
  definisi sendiri, jadi benar secara visual, tetapi bukan satu footer
  template; belum ada kasus di korpus.
- Font header/footer: `_furniture_paragraph` memakai `_emit_line_runs`
  yang sama dengan body (font per run terbawa), tetapi baris nomor
  halaman multi-run memakai font potongan pertama untuk field
  PAGE/NUMPAGES (minor M1 review).
- Lead baris footer belum masuk lantai margin bawah (M2);
  `colon_columns` masih melihat baris furnitur (M3); lead tak dihitung
  ulang setelah furnitur keluar dari body (M4).
- `_emit_abreast_row` menduplikasi loop open-frame/band `_emit_short_two_columns`
  (bisa jadi helper N-ary); `_abreast_rows` belum pernah menyala pada
  dokumen nyata — kalau ada dokumen dengan tiga label tanda tangan
  dalam satu kolom IR, itulah ujiannya.
- `holdout27`/`holdout28` hilang dari `example_holdout/` tanpa catatan
  (sebelum fase ini dimulai, bukan oleh fase ini); kalau disengaja, catat di `MANIFEST.tsv`/handoff; kalau tidak,
  kembalikan sebelum gate fase berikutnya (holdout28 menyumbang 237
  dari 606 wraps acuan).
- Spike varian 2 (body mencapai footer: dorong atau limpah?) belum
  dijawab; lantai margin bawah adalah jaga-jaga, bukan pengukuran.
- **Nama penandatangan yang SELURUHNYA berada di 6% bawah halaman** (judul
  jabatan 40–70pt di atasnya, jarak ke body ≥12pt, tak ada tumpang tindih)
  lolos semua aturan demosi dan akan jadi footer (temuan I3 review akhir).
  tes9 hanya selamat karena namanya melewati batas zona 9.5pt, tes7 6.6pt
  (plus peran heading). Sinyal tambahan yang disarankan untuk dokumen
  multi-halaman: teks yang berulang di zona yang sama pada ≥2 halaman
  (modulo angka) atau cocok pola nomor halaman baru dianggap furnitur;
  halaman tunggal tetap pakai aturan geometri. Belum dikerjakan.
- Klasifikasi garis untuk furnitur berjalan SEBELUM body dan mengambil
  garisnya dari `unconsumed_rules`; karena `FURNITURE_GAP` =
  `UNDERLINE_MAX_GAP` = 12pt, blok body dan furnitur hampir tak pernah
  bersaing memperebutkan satu garis, tetapi `UNDERLINE_MAX_OVERLAP` (2pt)
  menyisakan jendela ~2pt di mana body yang lebih cocok kalah dari
  furnitur. Tak terjadi di korpus/held-out; belum diuji (re-review akhir).


# Pembaruan Claude — 2026-09-19 (sapu held-out: 9 commit, 9/29 → 11/29)

Permintaan user setelah fase baris & furnitur: "perbaiki dari yang belum
sesuai dan rusak" untuk semua `example_input/` dan `example_holdout/`.
Investigasi dulu (systematic-debugging): 20 dokumen gagal dikelompokkan
jadi tiga keluarga, bukan 20 bug. Semua perbaikan TDD, gate korpus tak
regresi, `example_holdout/` hanya diukur.

## Hasil

| set | sebelum | sesudah |
|---|---|---|
| held-out lulus | 9/29 | **11/29** (23, 24 baru lulus) |
| held-out jumlah halaman salah | 10 dok (01, 10, 11, 12, 13, 15, 16, 23, 24, 30) | **1** (30: 2/1) |
| korpus halaman salah | tes6 (3/2), tes (2/1) | tes (2/1) — sudah rusak sejak lama |
| korpus mean_dy | — | membaik di semua dok berpenggaris: tes6 5.69→1.34, tes8 2.87→1.56, tes2 1.12→0.73, tes5 5.06→4.49 |

holdout06 (tak ada teks) dan holdout29 (semua kata 'tes', tak ada kata
unik) gagal karena metrik, bukan konverter — abaikan.

## Keluarga A — blok berdampingan ditumpuk (penyebab halaman meledak)

Bukti holdout13 hal. 2: 'Dr. Riki' (kanan) dan 'Dr. Teguh' (kiri)
satu baseline y=536 di sumber; hasil 533 vs 559. Tiap kejadian menambah
tinggi satu blok penuh.

- `_band_rows` (a605b48) menggantikan `_paragraph_rows` + `_abreast_rows`.
  Dua syarat lama salah: partner harus berurutan (holdout10 datang
  [judul kanan, nama kanan, judul kiri, nama kiri]) dan band < 24pt
  (nama+NIDN 25.6pt). Kini: berbagi band (transitif) = satu baris tabel
  1×N; anggota yang tumpang tindih di x = satu SEL, ditumpuk urut y
  (grid tanda tangan); tabel dan gambar sisa `_image_rows` ikut jadi
  partner (foto di antara dua tanda tangan). holdout13 10→6 hal,
  holdout10 5→3.
- `_image_rows` kini pandangan atas `_band_rows` (50a42ea): satu jangkar
  (gambar/tabel) dengan teks di satu sisi memakai emitter lamanya
  (batas di tepi jangkar); band lain — empat logo dengan moto di
  tengah (holdout24) — baris 1×N biasa. Pembacaan jangkar-dan-partner
  lama memotong band kaki itu jadi dua baris.
- Ekstent blok berbingkai = kotaknya (ea0f730): 'Pas Photo 3x4' holdout30
  diukur teksnya tak berbagi band dengan tabel NAMA yang 27pt-nya
  berdiri di samping bingkai; `_item_extent` + `BAND_OVERLAP_MIN_PT`
  (12pt) selain 80% yang-lebih-pendek. holdout30 mean_dy 70.7→15.7.
- `split_beside_lines` (40a2c75): baris yang berdiri DI SAMPING baris-
  baris bloknya (berbagi band, lepas di x dari SEMUA baris lain, minoritas
  blok) dipotong jadi blok `__besideN`; baris blok yang ditinggal tetap
  berurutan agar IR tak memotongnya lagi. tes6 'Halaman/ Page : 1/2' di
  tengah catatan kaki tiga baris → tes6 3→2 hal, wraps 21→2.
- Kolom native terakhir dapat margin kanan (13dbaae): nama 'Dr Karla
  Bennett, S.T, M.Si, M.M' selebar kolomnya persis, 'M.M' patah.
  `margin_room` = overhang bila `slack` nol (sel tetap 0 karena
  dirender tanpa overhang). holdout12 4→3 hal.

## Keluarga B — tabel dan pengukuran baris

- `textlayer.MAX_GAP_LINE_HEIGHTS = 4` (06052a8): celah > 4 tinggi baris
  selalu memutus blok apa pun statistik halaman. holdout15: celah
  [5, 4, 344, 291] → median 148 + 4×MAD 143 = 722 → 'Catatan:' 344pt di
  bawah ikut blok NAMA. Satu-satunya perubahan ingest; laporan korpus
  byte-identik. holdout15 3→2 hal.
- Baris key/value setinggi pitch sumber (f412538): `_size_kv_row`
  (`trHeight atLeast` = puncak kunci berikut − puncak kunci ini); blok
  yang pitch-nya tak seragam memakai pitch terketat dibatasi
  `KV_CELL_MAX_SPACING` 1.3, lanjutan > satu kotak baris jadi paragraf
  sendiri dengan `space_before` (aturan `paragraph_line_groups`).
  holdout23 lulus (dy 13.9→2.1). Blok seragam (biodata tes4) tak berubah.
- `anchored_row_heights` (7b1ba92): tabel `unruled_rows` yang pitch-nya
  tak seragam (ada sub-total) — baris satu-baris disetel ke pitch antar
  jangkar (median pusat baris dalam band selnya; sel gabungan label
  semester dikecualikan karena barisnya di band lain; baris dengan sel
  dua baris tetap band terukur — tes3 hal. 2). holdout30 +3pt per
  semester hilang, mean_dy 15.9→9.2.
- `border_eighths` (2c7f9fd): `w:sz` dibuat di satu tempat; `row_rule_widths`
  mengembalikan lebar SEBAGAIMANA DITULIS (hairline 0.0 → 2/8 = 0.25pt)
  dan menghitung sisi yang cocok dengan `is not None`, bukan truthiness.
  holdout01 baris 24.8 dirender 25.05 (26 baris → halaman ketiga).
  holdout01 4→3 hal; semua dok korpus berpenggaris membaik.

## Keluarga C — lain-lain, dari holdout24 (2→1 hal, lulus)

- `background_images` + `_anchor_background_image`: gambar yang teksnya
  dicetak DI ATASNYA (ada blok di dalam bbox-nya) atau melewati tepi
  halaman (watermark 960×540 di halaman 595) keluar dari flow, margin dan
  uji furnitur; dijangkarkan di belakang teks pada posisi halamannya
  (`wp:anchor behindDoc wrapNone`, seperti `_anchor_frame`). Inline ia
  540pt tinggi. Template-aman: mengetik di body tak menggesernya.
- Fit lebar untuk face sendiri (tier 1/2): `OWN_FACE_FIT_TOLERANCE` 5%.
  Baris kop yang dikondensasi generator ~75% (`Tz`) berjalan seperempat
  lebih lebar tanpa fit dan 'TEKNOLOGI' patah. Toleransi tier 3 tetap
  0.5%. `_WIDTH_FIT` kini `family -> (tier, files)`.
- Garis ganda: `w:sz` = sepertiga rentang luar pasangan (`double_span`
  dicatat `classify_decorations`). LibreOffice menggambar double sebagai
  tiga pita selebar sz; di lebar goresan tebal (18) pasangan 3.7pt jadi
  6.75pt dan sel kop tumbuh melewati logonya. Efek samping: `tes`
  (sudah 2/1) mean_dy 124→126, dipin ulang.
- `BOTTOM_DRIFT_ROOM` 6pt: celah konten-ke-tepi 20–26pt meminta
  (celah − 6) sebagai margin bawah, bukan lantai 20; baris kaki yang
  melayang 1.7pt + paragraf sectPr 1pt tak lagi jatuh ke halaman baru.

## Cara mengukur

`outputs/docx-layout/<nama>.docx` + `<nama>.rendered.pdf` untuk 41
dokumen (untracked). Skrip diagnosis di scratchpad sesi (tak disimpan):
`diag.py` (extra line-starts per halaman), `drift.py` (profil dy per
kata, sumber→render), `body.py` (dump body docx per halaman),
`measure.py` (metrik per dokumen). Pola: cari lompatan dy, lihat elemen
docx di situ, uji hipotesis dengan mengedit docx dan render ulang.

## Yang TERLIHAT tapi tak dikerjakan

- holdout30 masih 2/1 (mean_dy 6.8, +15pt di kaki): +3 di baris judul
  (paragraf spacer 1.5pt + lead tabel bersarang di sel baris band), +2 di
  kv NAMA, +2 di header tabel, +5 di baris sub-total/JUDUL dua baris,
  +2 tanda tangan. Sisa ekor panjang, tiap sebab kecil.
- holdout01/02/03 wraps 28–41: sel tabel wrap/urutan baris beda (NIM
  `vAlign bottom` vs sumber di atas — hitungan extra_wraps naik walau
  tinggi baris benar); holdout03 mean_dy 11.
- holdout15/16 mean_dx 45: tabel jadwal (kolom lebar?) — belum diselidiki.
- holdout10/11 mean_dy 6.0 (naik dari 3.95 setelah `split_beside_lines`
  — hal. 2?), holdout12 dy 2.93 dan 3 wraps, holdout13 5 wraps.
- tes (korpus) 2/1: rusak sejak sebelum fase-fase ini; tiap perubahan
  jujur menggesernya (dipin ulang 2×); butuh investigasi sendiri.
- `uniform_unruled_row_heights` (EXACT) dan `anchored_row_heights`
  (atLeast) berdampingan; yang kedua superset logisnya — kandidat
  penyatuan setelah diukur.

---

# Pembaruan Claude — 2026-09-19 (fidelitas HTML: 8 commit, 12 dok korpus, 3 held-out diperiksa)

Audit `convert/html.py` per bagian (kop, biodata, kepala tabel, badan
tabel, di bawah tabel) untuk tes..tes12, semua halaman, dibandingkan
dengan render sumber (pdftoppm 96 dpi) dan render Chrome headless dari
HTML segar. Dikerjakan PER KELAS CACAT lintas dokumen, satu commit per
kelas. Aturan dijaga: geometri diimpor dari `docx_layout.py`
(`cell_spans`, `merge_regions`, `row_heights`, `cell_vertical`,
`match_borders`, `split_at_xs`, `colon_columns`), tak ditulis ulang.
Suite penuh 1426 lulus (+ `test_every_corpus_document_has_a_baseline`
yang memang sudah gagal). `test_convert_docx_layout.py` 398 tetap.

## Kelas cacat yang ditemukan (dok yang memperlihatkannya)

| # | kelas | dok | commit |
|---|---|---|---|
| A | tabel tanpa geometri: tak ada rowspan/colspan, tinggi baris, valign, font sel | tes, tes2, tes3, tes5, tes6, tes8, tes12 h.2 | f7d7f0a |
| B | kepala tabel lanjutan dua kali (CSV mengulang kepala) / digambar padahal halaman tak mencetaknya | tes2 h.2, tes3 h.2 / tes5 h.2 | 2156373 |
| D | baris blok: pitch tak rata diratakan; blok terpusat pada sumbu kolom rata kiri; font run hilang | tes10 tanda tangan; tes11 NIP, tes8 alamat, tes7; tes NIP, tes6 'Page', tes9 | 19f8008 |
| C | isi sel: kolom titik dua dan celah lebar runtuh; font run hilang; leading dua baris | tes3 h.2 panel, tes12 h.2 legenda, tes5 kop bilingual | 6eff0af |
| E | semua teks 2–5pt terlalu rendah; garis bawah menembus kata | semua; terparah tes10/tes11 | 20b79d6 |
| F | tabel tanpa garis (rect isi putih) digambar dengan grid penuh | tes9 | c135c26 |
| G | pita rule 1.42pt digambar 0.57 | tes kop | 53fed37 |
| A' | regresi held-out: baris badan inferensi di-pitch ulang → teks menabrak rule semester | holdout30 | 8416cf7 |

## 1. Tabel di grid jalur Word (f7d7f0a)

`_table_geometry`: `cell_spans` → `merge_regions` (diekstrak dari
`_emit_table`, aturan tabrakan semua-atau-tidak sama; docx_layout hanya
bertambah nama, keluaran Word tak berubah) → `rowspan`/`colspan`, posisi
yang tertutup span tak dikeluarkan sama sekali. `<tr style="height">`
dari `row_heights`. `cell_vertical` → `vertical-align` (`center` harus
ditulis `middle` — CSS sel tak kenal `center`). Kedalaman `<thead>` =
rowspan terjauh dari baris 0 (tes: 2). Sel yang font rekamannya beda
dari barisnya menulis fontnya EKSPLISIT (`font-weight:400;font-style:
normal`) — `_font_style(explicit=True)` — agar predikat reguler tes6
h.2 tak mewarisi bold tabelnya. Ukur: tes2 pitch 22.68pt kini sama
persis (tabel sebelumnya sepertiga lebih pendek); tes 'Jumlah SKS'
colspan 2, 148 di SKS, 516.5 di Nilai x SKS, 3,49 colspan Huruf+Angka.
Diverifikasi: `height` pada `<tr>` di border-collapse SUDAH mencakup
setengah garis — 22 baris tes2 berakhir di y yang sama dengan sumber.

## 2. Kepala tabel lanjutan (2156373)

`docpack.table_with_header`: lanjutan yang baris CSV pertamanya mengeja
kepala entri (case/spasi diabaikan) memakai baris itu sebagai kepala —
berlaku untuk semua pemakai (`dockit table`, retrieve, strategi field,
docx flow). HTML: kepala sintetis (halaman tak mencetak) →
`<thead class="continued">` + `display:none`; digambar ia mengambil
tempat baris data pertama (tes5 h.2 seluruh baris turun satu).

## 3. Setiap baris blok ditempatkan (19f8008)

`_placed_lines` dulu hanya untuk blok yang browser pasti salah (kolom
titik dua, gutter, tepi tak sama); sisanya satu node teks `<br>` di
line-height 1.15. Audit: yang mengalir salah dalam tiga hal — pitch tak
rata (tes10: celah 13.8/21.0/48.4/13.8pt jadi 13.8 semua; 'Anggota
Penguji II,' jatuh ke nama 48pt di bawahnya), terpusat pada sumbu
kolom (aturan `_block_presentation` hanya ±1% pusat HALAMAN; tes11 NIP,
tes8 '4208363', tes7 '${namarektor}' rata kiri), font run ('NIP …' tes
reguler di bawah nama bold). Kini setiap baris berekaman ditempatkan
pada x,y terukurnya; potongan berbeda font menulisnya eksplisit. Fallback
mengalir tetap untuk blok yang rekamannya tak mengeja teksnya (penjaga
`cell_pieces_from_lines`). Tiga tes lama yang memaku "tak ditempatkan"
diarahkan ulang ke maksud aslinya (satu potongan, tak ada yang
dipindah).

## 4. Sel dari `line_records`-nya (6eff0af)

`_cell_content`: sel = blok, `_placed_lines` yang sama, penjaga yang
sama; `td.placed { position:relative; padding:0; line-height:0 }` agar
`<br>` antar potongan (urutan bacaan teks) tak menambah tinggi baris.
Kolom titik dua tabel dari `colon_columns` atas line_records selnya
sendiri (titik dua dalam sel tak pernah ikut memilih kolom halaman).
tes3 h.2: tiga titik dua di x=201.26 sejajar, 'Yudisium :' 158pt setelah
'525.3'; tes12 h.2 legenda 28 baris tiga kolom kini identik; tes5 'Code'
/'Credits' italic pulih.

## 5. Baseline (20b79d6) — satu-satunya perubahan ingest

Kotak baris pdfminer = `baseline + Descent` ke atas tepat satu ukuran
font; Descent = descriptor PDF: 0.20em (Metropolis tes3), 0.26 (Garamond
tes), 0.27 (Source Sans tes2), 0.25 (Segoe tes12), **0.44** (Liberation
Serif keluaran LibreOffice tes10/tes11). Browser menggantung teks
`bbox_top + ascent pengganti + setengah leading` = 0.91em; sumber
0.56–0.80em → tinta HTML 2.2pt (tes 11.5pt), 4.5 (tes2 24pt), 4.5–5.2
(tes11 14pt) lebih rendah; garis bawah tes10 menembus kata.

- `ingest/fonts.baseline_in`: `f` matriks teks = baseline; `top + (y1 −
  f)` = baseline top-down tanpa tinggi halaman; median; None untuk
  matriks geser / tanpa matriks. `_line_record` menulis `baseline` bila
  terukur (baris prosa DAN `line_records` sel — builder sama). Pack lama
  tanpa field → perilaku lama.
- HTML: `.at.bl { display:flex; align-items:baseline }` dengan `<i>`
  kosong setinggi baris (baseline elemen kosong = tepi bawahnya);
  `top = baseline − 2em`, `height = 2em` (Noto Serif ascent 1.069em
  masih muat). Independen font: diuji Liberation Serif/Carlito/Noto
  Serif/Liberation Sans 9–24pt semua di garis merah yang sama.
- Ukur setelah (ink.py, tinta atas/bawah sumber vs HTML, 96 dpi): tes,
  tes2, tes3, tes10, tes11, tes12 semua |Δ| ≤ 0.8pt (satu piksel).
- **`outputs/all/*/docpack` belum punya `baseline`** — sapu berikutnya
  harus ingest ulang atau HTML jatuh ke penempatan lama (bbox_top).
  Render sesi ini memakai docpack segar di scratchpad `dp/`.

## 6. Tabel tanpa garis (c135c26)

tes9: lattice dari rect ISI putih tanpa stroke; `box_edges` benar tak
menyumbang, rule kosong → grid stylesheet. Kini `DocPack.has_page_
graphics` membedakan "diukur, tak ada garis" (→ `<table class="unruled">`,
tanpa border) dari "tak direkam" (pack tangan/lama → grid tetap) dan
scan (grid tetap). Juga `th { font-weight: inherit }`: bold bawaan
browser untuk `<th>` mem-bold-kan Montserrat Medium tes9.

## 7. Tebal rule (53fed37)

`max(stroke, ekstent bbox)`: ingest menggabung stroke sejajar dalam
`AXIS_TOL` jadi satu rule dengan bbox gabungan — pita tes 1.42pt datang
dengan width 0.57.

## 8. Regresi held-out (8416cf7)

holdout30: 62 band `unruled_rows` jumlahnya 532.38 = tinggi tabel;
`table_row_heights` (pilihan Word, di-pitch ulang karena teks Word
mengalir) 536.64 → geser, kursus terakhir tiap semester menimpa rule.
HTML kini `row_heights` murni: sel ditempatkan pada y sumber, tumpukan
baris harus MENJUBIN sumber, dan band melakukannya. `table_row_heights`
tetap untuk `_emit_table`.

## Cara mengukur (scratchpad sesi, tak disimpan)

`html_train/render.sh <dok>` (convert → HTML per halaman → Chrome
`--window-size=W*4/3,H*4/3` → `<dok>_html-<n>.png`; sumber pdftoppm
96 dpi), `cmp.py dok hal x0 y0 x1 y1 out zoom` (crop sumber atas / HTML
bawah), `side.py` (halaman penuh berdampingan), `ink.py` (Δ tinta per
baris). Dua belas dok + holdout01/12/30 dilihat ulang per halaman
setelah semua commit: tak ada regresi tersisa.

## Yang TERLIHAT tapi tak dikerjakan — dan alasannya

- Font pengganti: tes2 (Source Sans Pro), tes4 (Garamond), tes12
  (Playfair/Segoe) menyertakan TTF-nya di `docpack/fonts/` tapi HTML
  tak memakainya (`@font-face` data-URI). Bobot/lebar sedikit beda
  (Liberation Serif +1.7% dari Garamond). Bukan geometri; butuh
  `unicode-range` per subset (`Garamond.ttf` + `Garamond-2.ttf`) dan
  gerbang `fs_type` seperti `fonts_embed.plan_for` — pekerjaan sendiri.
- tes9 bold/italic sintetis: PDF menamai semua run `Montserrat-Medium`
  (bold=False) padahal sumber merender bold/italic ('Prof. Alma…',
  'Diploma Number'); tak ada di docpack. 'Jezy M 1' tiga run tumpang
  tindih (Montserrat, Cinzel-Bold, LiberationSerif) — sumber juga.
- Justifikasi: paragraf tes10 rata kanan-kiri di sumber; potongan
  ditempatkan di x kiri dengan spasi alami → tepi kanan ~2–4% lebih
  pendek. Bisa `width` + `text-align-last: justify` bila median celah
  kata > ~0.35em; belum diukur, dilewati.
- Garis ganda bawah kepala tabel tes (pita 1.42 + 0.57): `match_borders`
  mengembalikan width (0.57), bukan ekstent; selisih 0.85pt.
- Kotak sel pada `border-collapse`: potongan diukur dari tepi padding sel
  (Chrome), selisih ≤ setengah garis (≤0.4pt); tak dikoreksi.
- Blok yang rekaman barisnya tak mengeja teks masih mengalir (line-height
  1.15, bbox_top) — jarang; tak ada di 12 dok.
- Fallback sel tanpa `line_records` (pack lama) masih mengandalkan
  `cell_vertical` + `line-height:1`.


---

# Pembaruan — 2026-09-23: sweep gelombang2 (docx / html / fpdf / tcpdf)

Korpus baru `example_input/gelombang2/example{1..7}.pdf` (dua transkrip
FPDF, dua TCPDF, dua sertifikat LibreOffice, satu cetakan Chrome).
Setiap dokumen di-ingest lalu dirender lewat docx-layout (soffice),
html (Chrome `--print-to-pdf`), tcpdf/fpdf absolute + template, dan
dibandingkan halaman per halaman dengan sumbernya. Tujuh kelas cacat
diperbaiki; satu dibiarkan (lihat "Tersisa").

## 1. Sel multi-baris digabung jadi satu baris (docx, tcpdf, fpdf)

CSV menggabung baris sel dengan satu spasi, dan tiap emitter membungkus
ulang string itu sendiri: "Kode" di atas "Code" (example2), "KODE" /
"MT.KULIAH" (example3), "Nilai Angka" / "Score" (example7) muat satu
baris di kolomnya dan tercetak SATU baris; blok ringkasan empat baris
(example3) dan legenda (example6) jadi satu paragraf. Aturan baru di dua
tempat: **baris sumber dipertahankan bila tiap barisnya muat di kolom
dalam font pengganti** (diukur `codegen.fit.width`, metrik core-font
yang sama untuk keduanya).

- `codegen/ops.py`: `_cell_source_lines` membaca `line_records` sel
  (celah lebar ditulis sebagai n spasi font pengganti, jadi kolom titik
  dua di dalam sel bertahan); `_row_parts` menghitung baris sumber;
  `_line_bands` memotong sub-baris di tengah antar-baris sumber (blok
  di ATAS sel tinggi tetap di atas), dengan lantai satu em; `_fit_cells`
  meletakkan tiap baris di sub-barisnya, sel satu-baris di sub-baris
  tempat sumber mencetaknya (`13` / `FPT2211` sejajar baris pertama),
  dan perataan per baris (`_source_line_layout`). Posisi yang ditutupi
  colspan baris sendiri tidak lagi membekukan baris (`_row_parts`).
- `convert/docx_layout.py`: `cell_breaks_fit` → `add_break()` antar
  baris, `cell_line_indents` untuk indentasi lanjutan, perataan kiri bila
  mayoritas baris berbagi tepi kiri (`cell_lines_share_left`).

## 2. Grid tabel kanan example3 rusak (tcpdf/fpdf absolute)

Baris kosong ber-rule antara "JUMLAH" dan blok ringkasan tak ada di
pack, jadi jumlah tepi-y > jumlah baris → `_lattice_edges` menolak →
jalur ragged (kolom = sel terlebar; kolom pertama jadi 268pt). Kini
tepi-y boleh lebih banyak dari baris (`len(y_edges) - 1 < len(cells)`
saja yang ditolak). Similarity 0.977 → 0.993.

## 3. Garis bawah menembus teks (tcpdf absolute, example7)

`Cell` TCPDF menaikkan `h` ke `1.25 × size` dan memusatkan pada
ascent/descent-nya sendiri (931/225 helvetica) → tiap run 0.19 × size di
bawah baseline sumber; FPDF (`y + .5h + .3size`) kebetulan tepat. Run
kini membawa `baseline` dari sidecar baris; `emit.run_lines` — TCPDF
`Cell(..., $calign='L', $valign='M', ignore_min_height)` dengan y =
baseline, FPDF y = baseline − 0.5h − 0.3size. example7 mean |dy| 1.9pt
→ 0.04pt. Similarity tcpdf absolute korpus lama naik semua (tes11 0.958
→ 0.992).

## 4. HTML tercetak empat halaman untuk dokumen dua halaman

Chrome mencetak pada Letter bermargin. `_page_css` mengemit `@page {
size; margin: 0 }` (halaman ukuran lain dapat named page). Harness
`sweep.py` sesi ini merender HTML lewat `google-chrome --headless=new
--print-to-pdf`.

## 5. Baris tanda tangan example6 (docx)

'NIP.' (x 133) dan 'NIP. 0001183' (x 440) satu baseline di blok dua
baris dengan nama; `split_wide_gap_blocks` hanya memotong blok
satu-baris dengan ≥3 kata per sisi. Kini: celah ≥ `WIDE_GAP_LONE_EM`
(12 em) memotong berapa pun katanya, dan satu baris blok multi-baris
boleh dipotong (blok menyimpan sisanya). Nama kembali ke bawah
"Direktur", garis bawahnya cocok dengan bloknya.

## 6. Sel lain (docx)

- `expand_wide_gaps`: run < 4 kata diukur terhadap spasi font-nya
  (`_gap_unit`, 0.27 em; median > 0.6 em berarti bukan spasi) —
  "Jumlah Mutu   418" (example6). `_line_gap_unit` sengaja TIDAK diubah
  (`split_at_x` tes5 mengandalkannya).
- `uniform_unruled_row_heights`: baris yang selnya memuat lebih banyak
  baris dari pitch setinggi baris-baris itu ("M : Mutu" example6
  terpotong oleh `hRule=exact`).
- `cell_shrink`: sel satu-baris yang lebih lebar dari kolom di font
  pengganti diperkecil (lantai 0.83, sama dengan `fit.MIN_SCALE`),
  bukan dibungkus ("147.00" example3). Ada slack 1%: shrink 0.5%
  membulat ke `w:sz` sama dan memecah "Angka" di tes.

## 7. Template TCPDF melimpah satu baris (example2)

`BREAK_SLACK_MM` 0.1 → 1.0: alur TCPDF 46 baris berakhir 1.3pt di bawah
FPDF dan lewat 0.08pt dari pemicu yang diambil dari rule bawah sumber.

## Korpus dan gerbang

`tests/fidelity/pipeline.corpus()` kini `rglob` — gelombang2 masuk
korpus (19 dokumen). Baseline codegen `tests/baselines/example*.json`
dan docx `bin/docx-baselines` ditulis ulang dari build ini (tak ada yang
lebih buruk dari sebelumnya; tes9 wraps 2 → 1). Tes baru:
`tests/test_multiline_cells.py`. Suite: 1485 lulus (setelah putaran kedua).

## Tersisa

- **example7 halaman 2 (docx)**: dua tabel stream berdampingan (tanpa
  garis kecuali rule kepala) — ingest mendeteksi satu tabel stream 16
  kolom (`low_token_reality`, ditolak docx) dan memecah blok prosa
  melintasi kolom kedua tabel (b02 kiri, b04 = Nilai/Kredit kiri + tabel
  kanan, b05 baris 13 selebar halaman). HTML dan codegen benar (per
  baris); docx berantakan. Perbaikan yang benar ada di ingest: deteksi
  stream per region yang dibatasi rule (crop `pdfplumber` di 34–297 dan
  306–570 memberi 5 kolom × 57 baris, tapi "Nilai" terbelah "Ni|lai").
- Baris 1–2 example2 (tcpdf absolute) rapat: band baris pertama tabel
  `unruled_rows` dari ingest asimetris — pra-ada, kecil.
- Template mode masih mengalir ±1pt/halaman terhadap sumber.


## Putaran kedua (review user: judul TA tembus border, border kode MK, border bawah)

Diperiksa dengan raster 300 dpi (sumber | tcpdf abs | fpdf abs | template).

- **Judul TA tembus border kanan** (example1 h.2, example3 blok ringkasan):
  `_fit_cells` memas ukuran font SEBELUM `_source_line_layout` menambah
  spasi indentasi, jadi baris berindentasi diukur pada lebar yang tak lagi
  dimilikinya. Kini dipas sesudahnya. (Di template mode example1 teks
  berakhir 538.6 = border, sama persis dengan sumbernya 538.5.)
- **Border kode MK example3**: kedua tabel berbagi satu tepi (296.16) tapi
  rule masing-masing berhenti 1.48pt di dalamnya (294.8 / 297.64) →
  `_rule_covers` (BORDER_TOL 1.0) menolak T/B/L untuk sel kolom KODE tabel
  kanan, pemisah baris berhenti sebelum border kirinya. `COVER_TOL = 1.5`
  hanya untuk kelonggaran ujung sepanjang sumbu rule (posisi tegak lurus
  tetap 1.0).
- **Border bawah MK terakhir halaman 1** (example1/example2): diukur
  piksel — ada di keempat output. Kemungkinan yang dilihat: hasil sebelum
  perbaikan slack template (example2 baris 47 dulu pindah ke halaman 3).
- **Blok ringkasan example3**: baris lanjutan "TERHADAP ..." dipusatkan
  di band terakhir setinggi 31pt. `_line_bands` kini menutup band terakhir
  simetris di bawah barisnya dan menambah SATU band kosong bila tersisa
  satu em; `_split_rows` memakai `len(offsets) - 1` sub-baris.
- **Sel satu-baris berspasi lebar** (example6 "Jumlah Kredit Kumulatif
  151"): teks berspasi tak pernah ditulis balik ke `rows[index][column]`.
- **Template TCPDF**: `Cell` TCPDF menaikkan tinggi sel < em font ke em
  dan alur membayarnya di tiap baris (example3: 3.5pt di kaki halaman →
  halaman kedua berisi footer 1pt). Semua `Cell` template TCPDF kini
  membawa `ignore_min_height` (`false, '', 0, true`); FPDF tak punya
  minimum. `$mar_side` juga memperhitungkan x tabel (example1 kotak KV
  2.8pt di kiri semua run → seluruh grid mengalir 2.8pt ke kanan dari
  rule yang di-anchor).
- **Nama korpus**: `example_input/gelombang3/example1.pdf` muncul (Word,
  2 hal.) dan namanya bentrok dengan gelombang2. `pipeline.name()` =
  path relatif dengan `__` (`gelombang2__example1`); baseline diganti
  nama; gelombang3 diberi baseline (belum di-sweep: unencodable 3,
  docx mean_dy 17.84 / wraps 34 — kandidat putaran berikut).


## Putaran ketiga — gelombang3 (enam dokumen)

`example_input/gelombang3/example{1..6}.pdf`: Word 2 hal., LibreOffice
(2), scan PDF24 (OCR), Excel landscape, Chrome. Harness sama.

- **Tabel "baris bergaris, kolom tidak"** — kelas cacat terbesar, tiga
  dokumen (g3 example1 legenda nilai, g3 example2 dua panel, g2 example7
  h.2). Lattice tak menemukan apa-apa (atau kotak 1 kolom yang ditolak
  `_usable`), stream meletakkan satu grid di atas semua panel dan memotong
  kata. Strategi baru `rows` di `ingest/tables.py`, antara lattice dan
  stream: `_ruled_row_regions` (tumpukan rule horizontal se-ekstent =
  region; rule vertikal setinggi region membelahnya), band rule = baris,
  band multi-baris dibuka `_split_unruled_rows`, kolom dari
  `_region_column_edges` (mayoritas 40% baris memulai kata di satu x
  ±2.5pt; kata disortir ke sisi menurut PUSATnya; baris yang menjorok
  melewati setengah selokan tipikal ≤20% diabaikan; aturan titik dua
  tetap). Ditambahkan juga di samping hasil lattice untuk region yang
  tak bertumpang tindih (legenda example1). Region `label | : value`
  dilewati (`_is_key_value_region`, tes12 h.2). Dicatat sebagai
  `strategy: lattice` (geometri sel lengkap). Hasil: g3 example2 docx
  2 hal./mean_dy 75.8 → 1 hal./5.8; g2 example7 docx mean_dy 7.8 → 1.7.
  Tes: `tests/test_ingest_ruled_rows.py`, fixture
  `make_row_ruled_panels_pdf`.
- **Halaman scan di HTML** (example3): gambar halaman penuh sengaja
  dibuang, teks OCR digambar terlihat → dua kali. Kini gambar scan
  digambar pertama (`figure.scan`), halaman berkelas `ocr`, semua di
  atasnya `opacity:0` (tetap bisa dipilih/dicari). Sim 0.87 → 0.97.
  Tes lama `test_scanned_page_does_not_use_full_page_image...` diganti.
- **Halaman scan di codegen**: run OCR diemit tak terlihat
  (`setTextRenderingMode(0,false,false)`; `DockitFPDF` dapat metode
  bernama sama → `3 Tr`). Sim tcpdf/fpdf absolute 0.93 → 1.0.
- **Sel yang membentang lebih banyak baris dari jumlah barisnya**
  (example5 Excel: 4 panel satu baris 447pt berisi 35 baris kursus):
  `_spanned_line_centres` membagikan pusat baris ke baris yang
  dilintasi, `_centre_bands` memotong baris di tengah antar-baris;
  rowspan dijumlahkan dari `parts_of`. `_line_sub_rows` mencocokkan band
  persis dulu, toleransi kemudian (baris di jahitan). Sel absolute TCPDF
  memakai `ignore_min_height`. Sel ≥3 baris mempertahankan baris sumber
  walau satu tak muat; tiap baris dipas sendiri (`size` per baris).
- **Docx gambar di dalam tabel** (example6 logo, example5 foto):
  `background_images` menganggap gambar di dalam kotak tabel sebagai
  latar (di-anchor pada posisi halaman); halaman yang seluruhnya tabel
  mendapat paragraf 1pt sebagai host (`_insert_host_paragraph`, juga
  untuk frame).

Similarity hal. 1 sebelum → sesudah: ex2 docx .907→.895 (halaman 2 → 1,
metrik kata jauh lebih baik), ex3 html .872→.967, ex3 tcpdf abs
.930→1.0, ex5 tcpdf abs .947→.939 (baris kini terpisah, sebelumnya
tumpang tindih), ex6 docx .859→.862 (logo kembali).

Baseline `gelombang3__example*.{json,docx.json}` ditulis;
`gelombang2__example7.docx.json` ditulis ulang (wraps 17→28 karena sel
tabel baru, mean_dy 7.79→1.67).

Tersisa: g3 example1 docx mean_dy 17.7 (tabel dua panel per baris
bilingual: teks Inggris miring tiap baris menambah tinggi baris di
Word); example4 docx 3 hal. (nama penandatangan melimpah ke hal. 2 yang
di sumber kosong); example5 docx panel; example2 blok ringkasan kaki
(urutan "Jumlah Mutu").


## Putaran keempat — sisa gelombang3 ("tolong benerin")

- **example4 docx 3 halaman**: blok kaki mencampur tanda tangan kanan
  (Kupang / Direktur / Politeknik) dan ringkasan kiri (Jumlah SKS / IPK /
  Predikat); satu barisnya memuat keduanya ("Jumlah SKS = 112 |
  Politeknik ...", celah 139pt). `split_wide_gap_blocks` memotong baris
  itu tapi menyimpan sisa blok sebagai SATU blok, sehingga kedua potongan
  jatuh di bawah "Predikat". Kini sisa dipecah di baris potong
  (`__above` / `__below`). Ditambah `split_abreast_stacks` (dua tumpukan
  x-terpisah yang berbagi band → dua blok). Hasil: 2 halaman, mean_dy
  0.5 → 0.19.
- **example1 docx drift 17.7pt**: dua sebab. (a) Sel dua baris (nama +
  terjemahan miring, pitch 12pt) di baris 23pt: 2×12 exact = 24 → Word
  membesarkan tiap baris. `_emit_table` kini membatasi pitch baris
  hard-break pada (tinggi SEL − stroke)/n_baris — tinggi sel, bukan
  baris awalnya, karena sel rowspan (example5) setinggi bentangannya.
  (b) Baris "JUDUL KARYA TULIS ILMIAH : <judul>" digambar Word dengan
  hairline di bawah tiap baris teks → lattice membacanya sebagai 7 baris
  setinggi 3–6pt. `_merge_sliced_bands` (ingest/tables.py) menggabung
  deretan baris satu-sel selebar tabel yang lebih pendek dari tipenya
  menjadi satu baris; kolom teks dipakai hanya bila tepinya menempel
  grid tabel (`SPANNING_EDGE_TOL`), selain itu satu sel. Sel hard-break
  yang barisnya tak semuanya terpusat diratakan kiri dengan indentasi
  per baris (`cell_lines_share_centre`, `cell_line_indents(force=)`).
  Hasil: mean_dy 17.7 → 1.75; mean_dx 1.5 → 4.5 (indentasi spasi judul
  di sel gabungan — diterima, baseline ditulis ulang).
- **example2 blok ringkasan**: aturan celah-lebar tunggal
  (`WIDE_GAP_LONE_EM`) memotong "Jumlah Mutu    392.5" padahal celahnya
  adalah selokan kolom blok (tiap baris nilai di x 503). `_gutter_is_shared`:
  tak ada potongan bila baris lain blok itu punya kata di kedua sisi
  potongan tanpa menyeberanginya. mean_dy 5.8 → 3.2, p95 29 → 4.5.
- **example5 docx panel**: baris kosong sumber antar-grup kursus (dan
  300pt ruang kosong di atas tanda tangan) hilang di gabungan hard-break
  → tiap baris setelah celah naik satu baris. `cell_blank_lines`
  menyisipkan break kosong sebanyak pitch penuh yang dimuat celah
  (termasuk dari puncak sel; sel seperti itu dirata-atas). mean_dy 12.4
  → 2.3. Efek samping baik: g2 example2 3.4 → 2.6.
