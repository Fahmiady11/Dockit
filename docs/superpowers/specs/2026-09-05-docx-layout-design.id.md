# Desain: `docx-layout` — rekonstruksi semantik ke Word native

Status: diusulkan
Tanggal: 2026-09-05

> Versi Indonesia dari `2026-09-05-docx-layout-design.md`. Kalau kedua berkas
> berbeda, versi Inggris yang berlaku — dia yang dirujuk oleh rencana
> implementasi dan review.

## 1. Tujuan

Menambah target konversi yang membangun ulang PDF digital sebagai
**konstruksi Word native** — paragraf sungguhan dengan alignment sungguhan,
tabel sungguhan dengan border sungguhan, gambar yang benar-benar
ditempatkan — alih-alih mereplikasi koordinat.

### Jurang yang ditutup desain ini

Diukur pada `file_input/tes.pdf` (transkrip akademik satu halaman: tabel
lattice padat, badan dua kolom, logo vektor), dirender lewat Word 16.112 dan
dibandingkan dengan sumbernya pada 110 dpi:

| Output | Halaman | Ink vs sumber | Border tabel | Alignment | Logo |
|---|---|---|---|---|---|
| PDF sumber | 1 | 100% | ada | ada | ada |
| `--to docx-exact` | 2 | **47,6%** | tidak ada | tidak ada | hilang |
| `pdf2docx` (hanya rujukan) | 1 | 87,6% | sebagian | ada | hilang |

`docx-exact` hanya me-render kurang dari setengah ink dokumen. Tiga akar
penyebab berhasil **diukur**, bukan diduga:

1. **Margin sel tabel default Word.** `TableNormal` membawa `tblCellMar`
   kiri/kanan `108` dxa = 5,4 pt per sisi. `build_grid` membuat lebar setiap
   sel grid tepat sama dengan bbox teksnya, sehingga setiap sel kekurangan
   10,8 pt. Dari 372 region teks di halaman ini, median lebar bbox adalah
   26,9 pt — **40,1% lebar yang bisa dipakai hilang pada sel median**. Teks
   jadi wrap, lalu `WD_ROW_HEIGHT_RULE.EXACTLY` memotong kelebihannya. Hasil
   yang teramati: `No. 482012024000385` → `No.`; `Fak. Sains dan Teknologi` →
   `Fak. Sains dan`; kolom `No` sebelah kanan `32, 33, 34…` → `3, 3, 3…`.
   Me-nol-kan `tblCellMar` pada berkas yang sudah dihasilkan memulihkan
   semuanya.
2. **Grafik vektor tidak ditangkap sama sekali.** Halaman ini membawa 2960
   operator stroke — lattice tabel, garis di bawah kop, kotak di sekitar
   `JUDUL SKRIPSI` dan `PREDIKAT`. `ingest/` tidak punya konsep garis atau
   persegi, jadi semuanya hilang. Datanya sudah tersedia: `pdfplumber`
   melaporkan `page.lines` 2960, `page.rects` 4, `page.edges` 2979.
3. **Gambar di dalam annotation appearance stream tidak terlihat.** Logo
   adalah JPEG 2048×1833 plus SMask di
   `/Annots[0]/AP/N/Resources/XObject/IMG/Resources/XObject/Img`.
   `Page.get_images()` milik `pikepdf` menyusuri form XObject yang terjangkau
   dari *content* halaman, tidak pernah dari annotation, sehingga melaporkan
   nol gambar. `pdfimages -list` menemukannya; menyusuri appearance stream
   secara langsung juga.

Poin arsitekturalnya lebih besar dari ketiga bug itu. Grid tak-terlihat
**berkelahi** dengan layout engine Word: dia bisa akurat secara posisi tapi
tak akan pernah rapi, tak pernah bisa diedit, dan setiap selnya berdebat
dengan metrik sel Word sendiri — dan kalah. Flow native **memakai** engine
itu — itulah sebabnya konversi rujukan di atas mencapai 87,6% dan tetap bisa
diedit.

### Kriteria keberhasilan

Diverifikasi dengan `dockit compare --mode text+visual` terhadap sumber,
dijalankan manual (lihat §12):

1. Tidak ada teks yang hilang. Setiap karakter yang ada di `pages/*.md`
   muncul di `.docx`, tanpa terpotong.
2. Garis tabel direproduksi dari data vektor sumbernya sendiri — untuk
   fixture transkrip, seluruh 13 garis vertikal dan 45 garis horizontal hadir
   sebagai border sel. (Konversi rujukan hanya menggambar 60 sisi border
   vertikal berbanding ~791 horizontal; desain ini tidak boleh mengulanginya.)
3. Gambar ditempatkan, termasuk yang berasal dari annotation.
4. Output benar-benar bisa diedit: paragraf `<w:p>` sungguhan dengan `w:jc`,
   `<w:tbl>` sungguhan dengan `<w:tcBorders>`, tanpa text box, tanpa grid
   penempatan.
5. Satu halaman masuk, satu halaman keluar.

### Bukan tujuan

- **Output setara piksel.** Diambil apa adanya dari desain report-anatomy
  §11: *pixel similarity for an arbitrary PDF — no; different layout engines;
  do not promise this.* Desain ini menyuplai **maksud** tata letak; Word yang
  melakukan penataan. Posisi garis akan bergeser beberapa poin (konversi
  rujukan terukur median 0,00 pt, maksimum 3,96 pt).
- **Penyematan font.** Sumber menyematkan Garamond sebagai subset TrueType
  (`FontFile2`, ~51 KB) dan mesin ini tidak punya Garamond terpasang,
  sehingga Word menyubstitusi dan metrik teks bergeser. Menyematkan subset
  font ke OOXML adalah pekerjaan tersendiri yang mandiri; dia disebut di §14,
  tidak diselesaikan di sini.
- **Halaman hasil scan/OCR.** Bbox-nya tidak presisi dan ukuran font hanya
  taksiran tinggi glyph. `fonts.size_is_estimated` sudah ada persis untuk ini
  dan dihormati, tapi input OCR di luar cakupan.
- **Tabel stream, urutan baca multi-kolom, deteksi list, promosi
  header/footer.** Semua ditunda ke spec kedua — lihat §14.
- **Regresi visual otomatis.** Tidak mungkin dilakukan offline (§12).

## 2. Yang tidak diganggu desain ini

- `manifest.json` **tidak** mendapat field baru. Semua di sini adalah sidecar
  per-halaman atau per-tabel, dengan alasan yang sudah didokumentasikan
  `write_table_cell_bbox`: manifest adalah indeks murah yang dibaca pertama
  pada setiap operasi, dan data di sini tumbuh mengikuti jumlah baris dan
  segmen.
- `docx`, `docx-exact`, `html`, `json`, `pdf-searchable` dan kedua generator
  `codegen` mempertahankan perilakunya. `docx-layout` bersifat menambah.
- Tanpa dependency baru. `pdfplumber` (MIT) dan `pikepdf` (MPL-2.0) sudah ada
  di `pyproject.toml` dan sudah membawa semua yang dibutuhkan.
- Larangan AGPL di `AGENTS.md` tetap berlaku. **PyMuPDF dan `pdf2docx` tidak
  dipakai.** `pdf2docx` muncul di dokumen ini semata sebagai titik rujukan
  hasil pengukuran; pendekatan arsitekturalnya diadopsi, kodenya maupun
  dependency-nya tidak.

## 3. Hubungan dengan desain report-anatomy

`2026-09-03-custom-report-ai-design.md` membahas wilayah yang bersinggungan,
dan desain ini sengaja diselaraskan dengannya, dengan satu penyimpangan yang
dicatat.

Yang selaras:

- Tabel kesetiaan §11-nya diadopsi menjadi daftar "bukan tujuan" desain ini.
- Loop verifikasi §10-nya adalah mekanisme yang dipakai di §12 sini; `dockit
  compare` dan `codegen.verify.page_similarity` sudah ada.
- Font enrichment §5-nya sudah selesai (`ingest/fonts.py`), dan desain ini
  mengonsumsinya, bukan menurunkan ulang wajah font.

Penyimpangan, dicatat secara sadar: desain tersebut di §9 mempertahankan
format output "unchanged in name, improved in fidelity", yang berarti `docx`
lah yang seharusnya menyerap perbaikan ini. Desain ini menambah target ketiga
sebagai gantinya. Alasannya: `docx` dan `docx-exact` dijaga oleh 57 tes yang
sudah ada di `test_convert_docx_exact.py` (32) dan
`test_convert_docx_advanced.py` (25), 68 KB banyaknya, dan kedua pendekatan
menjawab pertanyaan yang benar-benar berbeda — replikasi posisi versus
rekonstruksi yang bisa diedit. Menambah target menjaga kedua jawaban tetap
tersedia dan tidak berisiko regresi. Tinjau ulang setelah `docx-layout`
membuktikan diri pada dokumen nyata; meleburkan tiga target jadi dua itu
perubahan murah di kemudian hari, membatalkan regresi tidak.

## 4. Perubahan kontrak: docpack v2

`DOCPACK_VERSION` 1 → 2. Docpack v1 tidak punya sidecar, jadi `docx-layout`
memunculkan `DockitError("BAD_INPUT", …, hint="re-ingest the source PDF")` —
pola yang sudah dipakai `docx_exact.to_docx_exact` untuk dimensi halaman yang
hilang. Semua target lain tetap membaca docpack v1 tanpa perubahan.

Tiga sidecar per-halaman yang baru, plus satu perubahan bentuk pada sidecar
per-tabel yang sudah ada.

## 5. Geometri baris dan run — `pages/NNNN.lines.json`

```json
[{"block": "p0001_b03",
  "bbox": [70.87, 134.09, 541.56, 145.09],
  "runs": [{"text": "Peraturan Presiden Republik Indonesia Nomor 22 …",
            "font": {"name": "Garamond", "size": 11.0, "family": "Garamond",
                     "bold": false, "italic": false, "color": "#000000"}}]}]
```

Kenapa dibutuhkan: `blocks.json` menyimpan satu bbox untuk seluruh blok dan
satu font untuk seluruh blok, dengan baris-barisnya diratakan ke dalam `text`
yang digabung `\n`. Alignment, line spacing, dan indent baris pertama
semuanya adalah properti geometri **baris**, dan sebuah baris yang mencampur
wajah font — `JUDUL SKRIPSI :` bold diikuti nilai regular — tidak mungkin
diungkapkan oleh satu font.

`textlayer._lines()` sudah mengelompokkan kata menjadi baris lalu membuang
pengelompokannya; ini mempertahankannya. Run adalah hal baru: kata berurutan
pada satu baris dikelompokkan selama `(fontname, size)`-nya tidak
berubah. `fonts.describe` menyuplai `family`/`bold`/`italic` persis seperti
yang dilakukan `_make_block` hari ini, sehingga wajah font tidak mungkin
menyimpang antara kedua berkas.

Run dipecah berdasarkan `(fontname, size)`, bukan berdasarkan warna. Warna
diukur per run yang sudah jadi, bukan ikut menentukan pemecahannya:
pengelompokan berdasarkan warna menuntut pengelompokan pada level char, bukan
level kata, dan batas kata/char itulah yang justru didokumentasikan
`_assign_colors` sebagai hal yang berbahaya untuk diusik — meminta
`non_stroking_color` ke `extract_words` akan memecah ulang kata dan diam-diam
mengubah segmentasi blok. Konsekuensinya terbatas dan disengaja: sebuah baris
yang warnanya berubah di tengah sementara wajah fontnya tidak, akan dilaporkan
sebagai satu run dengan warna dominannya. Perubahan wajah font — justru hal
yang menjadi alasan keberadaan sidecar ini — tidak terpengaruh. Sub-proyek 2
harus membaca `color` sebuah run sebagai warna dominan run tersebut, bukan
sebagai jaminan keseragaman.

`block` mengunci setiap baris ke induknya sehingga `blocks.json` tetap
menjadi satu-satunya sumber urutan baca dan role. Urutan di dalam berkas
adalah top-down, sesuai `roles.finalize_block_order`.

## 6. Grafik vektor — `pages/NNNN.graphics.json`

```json
{"rules": [{"bbox": [31.18, 178.59, 586.77, 180.01], "width": 0.57, "dir": "h"}],
 "boxes": [{"bbox": [48.0, 1012.4, 566.9, 1049.6], "width": 0.57,
            "stroke": true, "fill": null}]}
```

Diisi dari `page.lines`, `page.rects` dan `page.curves`, dinormalkan ke
konvensi titik top-down codebase ini saat ditulis — `pdfplumber` mencampur
bottom-up (`y0`/`y1`) dan top-down (`top`/`bottom`) antar field pada objek
yang sama, dan semua konsumen yang sudah ada di sini mengasumsikan top-down.

**Penggabungan segmen adalah logika paling berisiko dalam desain ini.** 2960
segmen garis di halaman itu sebenarnya menggambarkan sekitar 13 garis
vertikal dan 45 garis horizontal; setiap garis panjang digambar sebagai
banyak stroke pendek. Kalau ditulis apa adanya, converter akan menghadapi
2960 keputusan border yang berdiri sendiri. Maka:

```
merge_collinear(segments, tol) -> rules
```

Mengelompokkan segmen yang berbagi koordinat sumbu dalam toleransi `tol`,
lalu menggabungkan yang rentangnya bersentuhan atau bertumpang, dengan
mempertahankan lebar stroke terbesar dalam kelompok. Murni — dict biasa
masuk, dict biasa keluar, tanpa `pdfplumber` dan tanpa `python-docx` — dan
diberi disiplin tes terisolasi yang sudah dibawa `docx_exact.build_grid` dan
`textlayer._gap_threshold`, dengan alasan yang sama: dia baru, dia geometris,
dan di situlah kesalahan senyap paling mahal harganya.

Batas atas jumlah segmen input menjaga halaman patologis. Melewati batas,
penangkapan grafik dilewati dan peringatan manifest dikeluarkan; converter
lalu turun kualitas menjadi tanpa border, bukan gagal. Ini mengikuti konvensi
ingest yang sudah ada: memperingatkan, bukan melempar error, untuk kejutan
yang berasal dari bentuk dokumen.

## 7. Penempatan gambar — `pages/NNNN.images.json`

```json
[{"name": "p0001_i01.png", "bbox": [281.12, 23.84, 337.12, 75.84],
  "src": "annot"}]
```

Hari ini `write_image` mencatat byte di bawah sebuah nama, dan
`pages_index[].images` hanya sebuah hitungan — tidak ada posisi di mana pun,
jadi gambar tak mungkin ditempatkan. Sidecar ini menambahkan persegi
halamannya.

`src` membedakan asal karena kedua jalur menurunkan posisi secara berbeda:
persegi gambar dari content stream berasal dari CTM yang berlaku pada
operator `Do`-nya, sedangkan milik annotation berasal dari `/Rect`
annotation.

`ingest/images.py` mendapat penyusuran annotation: untuk setiap annotation
halaman, susuri resource `/AP/N` mencari image XObject, dengan menghormati
form XObject bersarang. Pada dokumen contoh ini memulihkan logonya —
diverifikasi saat desain, terekstraksi bersih pada 118×110 dengan kanal alfa
utuh.

Perilaku `extract_images` yang sudah ada dan bentuk peringatannya
dipertahankan apa adanya; ini sumber tambahan, bukan penulisan ulang.

## 8. Font per sel tabel — `tables/<id>.bbox.json`

Entri per-sel berubah dari bbox telanjang menjadi
`{"bbox": […], "font": {…}}`.

`ingest/tables.py._font_of` saat ini mengukur dua skalar per tabel — satu
wajah header dan satu wajah badan — dan `docx_exact` menerapkan milik baris 0
ke header serta wajah badan ke sisanya. Itulah sebabnya baris bold
`Jumlah SKS` dan `Indeks Prestasi Kumulatif (IPK)` ter-render regular.
Pengukuran per-sel memperbaikinya, dan memakai kembali `_font_of` tanpa
perubahan dengan memanggilnya per bbox sel, bukan per tabel.

Ini mengubah bentuk berkas yang sudah ada, dan itulah yang membuat kenaikan
versi menjadi **perlu**, bukan sekadar rapi. `DocPack.table_cell_bbox`
mempertahankan kontraknya yang terdokumentasi — "absent is a legitimate
state, return `None`" — beserta fallback `cell_bbox` manifest v1-nya,
sehingga `docx_exact` tetap bekerja pada docpack lama maupun baru.

## 9. Converter: inferensi properti paragraf

`convert/docx_layout.py`. Inferensi murni dulu, `python-docx` hanya di tepi —
struktur yang dipakai `docx_exact`, dengan alasan keteruji-an yang sama.

```
infer_alignment(line_bboxes, column_bbox) -> "left"|"center"|"right"|"justify"
infer_spacing(line_bboxes, font_size)     -> kelipatan line spacing
infer_indent(block_bbox, line_bboxes, column_bbox) -> (left, first_line)
infer_gaps(prev_block, block, next_block) -> (space_before, space_after)
```

Aturan `infer_alignment`, berurutan: kiri bila `x0` hampir konstan di seluruh
baris dan `x1` bervariasi; kanan bila sebaliknya; tengah bila
`x0 − column.x0` dan `column.x1 − x1` sepakat dalam toleransi pada setiap
baris; justify bila setiap baris kecuali yang terakhir mengisi penuh kolom.

Kasus yang halus adalah **blok satu baris**, di mana tengah dan kiri tak
terbedakan dari bloknya sendiri — judul yang di-tengah dan yang rata-kiri
punya geometri baris yang identik. Diselesaikan terhadap kolom teks halaman,
dihitung sebagai gabungan bbox blok badan di halaman itu, sehingga
`TRANSKRIP AKADEMIK` dikenali sebagai ter-tengah. Bila kolomnya sendiri tidak
mantap ditetapkan, jawabannya **kiri**: desain ini tidak menebak tengah dari
satu baris, dengan prinsip yang sama seperti "ambiguous regions warn rather
than guess" pada desain report-anatomy.

Margin halaman berasal dari gabungan bbox konten, **bukan** nol. `docx_exact`
menetapkan keempat marginnya nol karena grid-nya memiliki posisi absolut;
flow butuh margin sungguhan, dan section bermargin nol akan mendorong
penataan paragraf Word sendiri menabrak tepi kertas.

## 10. Converter: grafik menjadi border

```
match_borders(cell_bbox, rules, tol) -> {"top":…, "bottom":…, "start":…, "end":…}
```

Untuk satu persegi sel, tentukan sisi mana dari keempatnya yang punya garis
tergabung terbentang di sepanjangnya dalam toleransi, dan pada lebar stroke
berapa. Setiap sisi berisi lebar, atau tidak ada.

Ini fungsi yang menjawab cacat terburuk konversi rujukan. Terukur pada output
rujukan: 396 sisi border `top` dan 395 `bottom` digambar, berbanding **29
`start` dan 31 `end`** — pemisah kolom vertikal sama sekali tidak ada di
bawah header, dan garis vertikal terbaiknya hanya mencapai 42,8% kesinambungan
di tempat garis sumbernya utuh setinggi penuh. Garis-garis itu tidak pernah
hilang dari PDF-nya; mereka hilang di dalam heuristik border alat tersebut.
Menurunkan setiap sisi dari `rules` — data vektor sumber yang sebenarnya —
jelas lebih setia daripada menginferensinya, dan ini satu-satunya tempat
desain ini seharusnya **melewati** rujukannya, bukan menyamainya.

Garis yang tidak dikonsumsi sel tabel mana pun diklasifikasi sekali:

- garis horizontal yang membentang selebar kolom teks tepat di bawah sebuah
  heading → border bawah paragraf itu
- kotak yang melingkupi tepat satu blok → keempat border paragraf itu
- kotak yang melingkupi beberapa blok → satu tabel sel-tunggal yang
  membungkus mereka, dan begitulah `JUDUL SKRIPSI` serta `PREDIKAT`
  direproduksi
- sisanya → dibuang, dengan peringatan yang menyebutkan jumlahnya

## 11. Converter: emisi

Per halaman, dalam urutan baca `blocks.json`: sebuah paragraf, sebuah tabel,
atau sebuah gambar.

- **Paragraf** membawa alignment, spacing, indent, dan jarak hasil inferensi;
  run berasal dari `lines.json`, sehingga baris bercampur wajah font tetap
  utuh.
- **Tabel** adalah tabel Word sungguhan: `tblLayout` fixed, lebar kolom dari
  bbox sel, border per-sel dari `match_borders`, font per-sel dari §8, dan
  alignment teks sel diinferensi dari posisi teks di dalam selnya sendiri.
- **`tblCellMar` di-set nol pada setiap tabel yang dihasilkan.** Ini akar
  penyebab hasil pengukuran §1.1, dirancang masuk sejak awal alih-alih
  ditemukan ulang nanti.
- **Tinggi baris tidak dipaksa `EXACTLY`.** Aturan itulah yang mengubah
  luapan menjadi pemotongan senyap. Baris flow menyesuaikan diri ke isinya.
- **Gambar** ditempatkan inline dalam urutan baca pada ukuran yang diberikan
  bbox-nya; gambar berdiri sendiri di atas heading pertama — logo — menjadi
  paragraf ter-tengah miliknya sendiri.

## 12. Verifikasi

Perkakasnya sudah ada dan dipakai kembali, bukan dibangun ulang:
`dockit compare --mode text+visual` melaporkan kemiripan per-halaman melalui
`codegen.verify.page_similarity`, dan `ops/compare.py` menulis
berdampingannya.

Me-render `.docx` kembali menjadi PDF membutuhkan Word atau LibreOffice, dan
keduanya bukan dependency project ini serta keduanya tak bisa diasumsikan
ada. Maka:

- **Regresi visual otomatis dinyatakan bukan tujuan.** Suite tes menegaskan
  struktur, tidak pernah tampilan.
- Kesetiaan dikonfirmasi oleh manusia yang menjalankan `dockit compare` pada
  output yang sudah dirender, saat review, pada dokumen nyata.

Tiga lapis tes, dalam urutan seberapa besar mereka melindungi:

1. **Tes unit fungsi murni** — `merge_collinear`, `infer_alignment`,
   `match_borders`, `infer_spacing`, `infer_indent`. Dict buatan tangan, tanpa
   `pdfplumber`, tanpa `python-docx`. Ini jaring keselamatan yang sebenarnya,
   dan ini disiplin yang sudah ditegakkan `build_grid` dan `_gap_threshold`.
2. **Tes docpack sintetis** — direktori docpack buatan tangan lewat
   converter, menegaskan `document.xml` yang dihasilkan: sisi border per sel,
   nilai `w:jc`, `tblCellMar` yang di-nol-kan, jumlah run dan flag bold.
   `test_convert_docx_exact.py` adalah templatnya.
3. **Tes ingest** — fixture PDF yang di-generate, menegaskan isi sidecar.
   Fixture di-generate dan tidak pernah di-commit, sesuai `AGENTS.md`.

Catatan soal determinisme: fixture wajib menyertakan dokumen yang garisnya
digambar sebagai banyak segmen pendek, karena `merge_collinear` adalah bagian
yang paling mungkin mengalami regresi dan pengurangan 2960→~58 pada
transkrip itu satu-satunya bukti dunia nyata yang dia punya sejauh ini.

## 13. Risiko dan keterbatasan yang diterima

| Risiko | Mitigasi |
|---|---|
| Toleransi `merge_collinear` salah setel — menggabungkan garis yang berbeda, atau meninggalkan garis terpecah | fungsi murni, tes terisolasi, fixture dengan garis yang sengaja dipecah; terpecah adalah kegagalan yang terlihat dan lebih baik daripada tergabung berlebihan |
| Inferensi alignment satu baris menebak salah | diselesaikan terhadap kolom teks halaman; default ke kiri alih-alih menebak tengah |
| Tinggi baris minimum Word sendiri tetap memaksa pergeseran vertikal | diterima dan didokumentasikan; flow, bukan posisi, yang dijanjikan target ini |
| Substitusi font membuat metrik teks tetap meleset | di luar cakupan per §1; disebut sebagai pekerjaan lanjutan di §14 |
| Sidecar memperbesar docpack | hanya sidecar, manifest tak disentuh; dimuat saat dibutuhkan oleh satu-satunya konsumen, persis seperti `tables/<id>.bbox.json` |
| Kenaikan ke docpack v2 memaksa re-ingest | `DOCPACK_VERSION` ada untuk ini; target lain tetap membaca v1; pesan error menyebut cara memperbaikinya |
| Tiga target docx untuk dirawat | penyimpangan tercatat di §3, dengan syarat tinjau-ulang yang eksplisit |

## 14. Pemecahan

Terlalu besar untuk satu rencana implementasi. Diurutkan berdasarkan
ketergantungan, dan berdasarkan nilai yang dihasilkan per satuan risiko:

1. **Penangkapan geometri** (§5–§8) — sidecar docpack v2 dan pekerjaan ingest
   di belakangnya. Menambah, belum ada converter, dan berguna secara mandiri:
   `html` dan kedua target `codegen` juga bisa mengonsumsi garis.
2. **Paragraf `docx-layout`** (§9, §11) — emisi flow dengan alignment,
   spacing, dan indent hasil inferensi. Menghasilkan perbaikan yang terlihat
   pada dokumen berbentuk prosa, bahkan berdiri sendiri.
3. **Tabel dan border `docx-layout`** (§10) — bagian yang melewati konversi
   rujukan, dan bagian yang menjadi tumpuan kelas dokumen transkrip.
4. **Penempatan gambar** (§7 sisi konsumen) — bagian terkecil, memulihkan
   logo.

Ditunda ke spec kedua, sesuai kesepakatan saat desain: tabel stream, urutan
baca multi-kolom, deteksi list, promosi header/footer. Semua itu inferensi
heuristik; butir 1–4 di atas adalah pemindahan deterministik geometri yang
sudah dikandung PDF-nya. Keduanya membawa profil risiko yang berbeda dan
tidak seharusnya berbagi satu rencana.

Penyematan font adalah bagian ketiga yang mandiri, dan satu-satunya rute
untuk menutup jurang metrik yang ditinggalkan substitusi.
