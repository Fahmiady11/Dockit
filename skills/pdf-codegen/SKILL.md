---
name: pdf-codegen
description: Generates runnable TCPDF or FPDF PHP source that reconstructs a document, either as a reusable template or as a position-faithful replica. Use when the user wants PHP code that produces a PDF like the one they have.
license: MIT
compatibility: Requires Python 3.14, the dockit venv (run ./setup.sh), a docpack from doc-ingest, and (only for --verify) a PHP CLI plus a locally installed copy of TCPDF or FPDF, neither of which ships with dockit.
---

# pdf-codegen

Requires a docpack. If you don't have one yet, run the `doc-ingest` skill
first.

## The command

    dockit codegen <docpack> --target {tcpdf,fpdf} --mode {flow,absolute} -o out.php

Both `--target tcpdf` and `--target fpdf` are fully implemented, working code
generators — neither is a stub. They emit different PHP APIs (see
[tcpdf](references/tcpdf.md) and [fpdf](references/fpdf.md)); pick whichever
library the destination project already uses.

## `--mode flow` vs. `--mode absolute`

| Mode | Output | Use when |
| --- | --- | --- |
| `flow` | `MultiCell` per text block, in document order, letting the library handle line wrapping and page flow | Building a **template** meant to be edited and reused with new data |
| `absolute` | The page at its recorded size and orientation, with `SetXY` + `Cell` per text run, `Line`/`Rect` for the source's rules and filled boxes, `Image` for each placed image, and table grids at their measured column widths and row heights | Reproducing an **existing layout** as faithfully as possible |

`flow` mode is the starting point for turning a document into a fillable
template — see [templating](references/templating.md) for how to replace its
literal values with variables. `absolute` mode is for "make PHP that draws
this exact page again," and is the mode `--verify` is most useful against,
since position-faithfulness is exactly what it's measuring.

`--pages 1,3-5` limits generation to a page subset (default: every page in
the docpack).

### What `absolute` mode reads

Fidelity comes from docpack sidecars, so a **v4 docpack gives the best
result**. Page size and orientation come from the manifest; text position
from `pages/NNNN.lines.json`; rules and filled boxes from
`pages/NNNN.graphics.json`; image placement from `pages/NNNN.images.json`;
table column widths, row heights, per-cell fonts and per-cell borders from
`tables/<id>.bbox.json`.

Where a sidecar is missing the generator degrades and says so on the
receipt rather than failing:

| Warning | Meaning |
| --- | --- |
| `page N: no line geometry; emitted block-level` | An OCR'd page, or a pre-v4 docpack. Text is placed per block, split on newlines. Re-ingest for per-line placement. |
| `page N: no recorded page size; assumed A4 portrait` | A hand-built docpack. Coordinates land on A4. |
| `table <id>: no cell geometry; emitted with uniform widths` | Pre-v2 table data. Columns are evenly divided. |
| `page N: image <name> has no recorded placement; skipped` | Ingest captured the bytes but no rectangle. |
| `<family> -> helvetica (core-font fallback)` | Outside the five core fonts. |

When any image is emitted, `codegen` also copies the docpack's `images/`
directory next to the generated `.php`, because the `Image()` calls it
writes are `__DIR__`-relative. Both are listed in the receipt's `out`.

## `--verify`: separating generated code from working code

    dockit codegen <docpack> --target tcpdf --mode absolute -o out.php --verify --lib-path /path/to/tcpdf

When `php` is on `PATH` (`dockit doctor` reports it), `--verify` actually
executes the generated PHP, rasterizes the PDF it produces, and reports a
per-page pixel-similarity score (0.0-1.0) against the source page's own
render. **This machine does not have TCPDF or FPDF installed** — `dockit
doctor` shows `php` present, but the library itself is a separate PHP
dependency this project does not vendor. Without `--lib-path <path to your
local TCPDF/FPDF install>`, `--verify`'s result honestly reports:

```json
"verify": {"ran": false, "similarity": null,
           "warnings": ["TCPDF/FPDF not found; pass --lib-path <path to the library> to run verification"]}
```

This is not a failure of `dockit codegen` — the PHP file it wrote is still
complete and syntactically valid (`php -l out.php` will pass); it simply
means the render-and-compare step was skipped because there was nothing
locally installed to run it against. If you (or the user) do have TCPDF or
FPDF installed somewhere, pass its path as `--lib-path` and rerun with
`--verify` to get a real similarity score; also pass `--source
<original.pdf>` if the docpack's recorded source path isn't reachable from
where you're running the command.

## Font mapping is the usual failure

Every generator maps embedded PDF font names onto one of five PDF core fonts
(`helvetica`, `times`, `courier`, `symbol`, `zapfdingbats`) via
`dockit.codegen.fonts.map_font`, which takes the whole font record (not a
name string) and returns `(family, style, warning)`.
A font this mapping doesn't recognize falls back to `helvetica` and is
reported on the receipt as `<family> -> helvetica (core-font fallback)`,
once per family. Check the receipt's `warnings` before you spend time
debugging a low similarity score — an unmapped family is still the most
common cause, it is just no longer silent; see
[fonts](references/fonts.md) for the exact mapping table.

## When it goes wrong

| Receipt code | What to do |
| --- | --- |
| `BAD_INPUT` on `--mode`/`--target` | Use one of `flow`/`absolute`, `tcpdf`/`fpdf` |
| `NOT_FOUND` (docpack) | Run `doc-ingest` first |
| Similarity below 0.85 for a page | Font fallback (see above), or the page uses a role/feature the IR builder emits generically — check that page's blocks |
| `php -l` fails on the output | This should not happen from valid input; treat as a bug and inspect the generated file directly |

Details: [tcpdf](references/tcpdf.md) · [fpdf](references/fpdf.md) ·
[fonts](references/fonts.md) · [templating](references/templating.md)

## Next

- Just need the document in another *format*, not PHP source? → the
  `doc-convert` skill.
