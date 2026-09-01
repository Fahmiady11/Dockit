# Dependency stack and licensing

| Job | Library | License |
| --- | --- | --- |
| split, merge, insert, page metadata | `pypdf` | BSD-3 |
| text, bbox, layout, tables | `pdfplumber` / `pdfminer.six` | MIT |
| repair, recompression | `pikepdf` (wraps `qpdf`) | MPL-2.0 / Apache-2.0 |
| images, deskew, downsample | `Pillow` | MIT-CMU |
| OCR | `pytesseract` driving tesseract 5.5 | Apache-2.0 |
| Word output | `python-docx` | MIT |
| test fixtures | `fpdf2` | LGPL-3.0 |
| rasterize (subprocess, not linked) | `pdftoppm` (poppler-utils) | GPL-2 |
| date coercion | `python-dateutil` | Apache-2.0 / BSD-3 |

All of the above are permissive (or, for `pdftoppm`, invoked as a subprocess
rather than linked, which keeps GPL-2 out of this project's own licensing
obligations).

## PyMuPDF and the system PDF/PostScript interpreter are avoided by design, not merely absent

Both are genuinely capable and both can be present on a development machine
by coincidence (the PostScript-and-PDF interpreter many Linux distros bundle
as `gs`; PyMuPDF is a common `pip install` away) — that is exactly why this
needs to be stated plainly rather than left to be discovered by a missing
import. **Neither is invoked anywhere in this codebase, and this is a
deliberate licensing decision, not a temporary gap:**

- **PyMuPDF (`fitz`)** is licensed **AGPL-3.0** (with a commercial license
  available from Artifex). AGPL's obligations extend to software that merely
  *communicates* with it over a network, which is a much stronger copyleft
  reach than typical GPL — a genuinely bad fit for a toolkit meant to be
  embeddable in commercial or closed-source work. It is not installed by
  `setup.sh`, not a dependency of this project, and not referenced by any
  `dockit` module. If a future build ever added it as an explicit,
  clearly-labeled opt-in (e.g. a `--backend mupdf` flag), that would need its
  own AGPL notice at the point of use — no such flag exists today.
- **The `gs` interpreter** (the common PDF/PostScript post-processor many
  toolchains reach for) has been AGPL-3.0 since version 9.56 (it was
  GPL/commercial dual-licensed before that; the AGPL switch is why it can no
  longer be treated as a safe default dependency). `dockit compress`
  deliberately does the same job — recompressing streams and downsampling
  images — using `pikepdf` (MPL/Apache) for stream work and `Pillow`
  (MIT-CMU) for image resampling instead. `gs` may happen to be present on a
  given machine (many Linux distros ship it for unrelated reasons; it is not
  in `dockit doctor`'s backend list, since nothing here ever probes for it)
  but nothing in this codebase shells out to it, and nothing here should ever
  be changed to do so.

## Graceful degradation

`dockit doctor` reports every backend from `dockit.backends._PY` / `_BIN`:
whether it's present, its version, what capability its *absence* costs, and
the exact command that installs it. Every command that needs a backend calls
`backends.require(...)` up front, which raises `MISSING_BACKEND` naming
everything missing and the install command(s) — never a raw import
traceback.
