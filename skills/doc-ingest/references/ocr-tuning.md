# OCR tuning

`dockit ingest` runs OCR through `pytesseract` against tesseract 5.5. Two
internal parameters are **not** exposed as CLI flags today, and this reference
says so plainly rather than inventing flags that don't exist:

- **DPI is fixed at 300** for every page sent to OCR (`ingest/__init__.py`
  hardcodes `ocr_dpi = 300`). `dockit rasterize` and `dockit compress` do take
  a `--dpi` flag, but `dockit ingest` does not — there is no way to make OCR
  run at a higher or lower resolution from the CLI.
- **Page-segmentation mode (`--psm`) is fixed at `3`** (fully automatic page
  segmentation, no orientation/script detection), passed straight to
  `pytesseract.image_to_data`. There is no `--psm` flag on `dockit ingest`.

If you were hoping to raise DPI or change PSM to fix a bad OCR result, that
lever is not available in this build. What you actually have:

## The levers that exist

| Flag | Effect |
| --- | --- |
| `--lang eng\|ind\|eng+ind` | Only these are installed. Mismatched language is the single biggest cause of bad OCR — an Indonesian transcript OCRed as `eng` will misread diacritics and common Indonesian words as garbage. Always pass `--lang eng+ind` for a bilingual or ambiguous document; there is no accuracy cost to including a language that isn't actually present. |
| `--preprocess contrast` | Runs `ImageOps.autocontrast` on a grayscale copy before OCR. Helps scans that are faint, low-contrast, or unevenly lit (a photo of paper rather than a flatbed scan). |
| `--preprocess denoise` | A 3x3 median filter. Helps scans with speckle noise (old photocopies, low-quality phone photos). |
| `--preprocess deskew` | Rotates using tesseract's own orientation detection (`image_to_osd`), only when the detected angle is >= 0.5 degrees. Runs automatically even with no `--preprocess` flag at all — you never need to ask for it unless you're also asking for other steps, in which case list it explicitly (steps are not additive with the default). |
| `--preprocess grayscale` | Strips color before OCR. Rarely changes results by itself; mostly useful combined with `contrast`. |
| `--ocr force` | Forces OCR on every page, including ones with an existing text layer. Use this when a "sandwich" PDF's existing text layer is wrong (e.g. it came from a different, botched OCR pass) — `--ocr auto` will otherwise trust that existing layer and never re-read the page itself (see `troubleshooting.md`). |

Preprocessing steps are comma-separated and only apply to pages that get
OCRed: `--preprocess deskew,denoise,contrast`.

## Recovering a low-confidence page

The manifest's `ocr.low_conf_pages` list (and the ingest receipt's warning
naming them) tells you which pages fell under 80% mean confidence
(`ocr_mod.LOW_CONFIDENCE = 0.80`). Since DPI can't be raised, recovery is:

1. Confirm `--lang` actually matches the page's language(s).
2. Re-ingest with `--preprocess contrast` (and `denoise` if the source looks
   noisy).
3. If the page is a genuine photo of paper (not a flatbed scan), also try
   `--preprocess deskew,denoise,contrast` together.
4. If confidence is still low, treat the page's text as unreliable in your
   answer and say so — do not silently present it as ground truth. Rendering
   the page (`--render`) and looking at the image is the honest fallback.

## Multi-language documents

`--lang eng+ind` runs both language models together in one tesseract pass, not
sequentially. It is the right default for any Indonesian institutional
document (transcripts, certificates, government forms) that mixes Indonesian
prose with English headers or vice versa. Only `eng`, `ind`, and `osd`
(orientation/script detection, used internally by deskew) are installed —
requesting any other language fails fast with `BAD_INPUT` and the exact list
of what's available, before any page is processed.
