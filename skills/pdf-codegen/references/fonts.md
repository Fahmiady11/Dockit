# Font mapping

`dockit.codegen.fonts.map_font(name)` maps an embedded PDF font name to a PDF
core font family plus a style string (`''`, `'B'`, `'I'`, or `'BI'`). Core
fonts are the only ones guaranteed available in every PDF viewer with no
embedding, which is why both generators target them rather than trying to
embed the source document's actual font files.

## The mapping table

| Canonical family | Recognized aliases (case/space/hyphen/underscore-insensitive substring match) |
| --- | --- |
| `helvetica` | `helvetica`, `arial`, `liberationsans`, `sans` |
| `times` | `times`, `timesnewroman`, `liberationserif`, `serif` |
| `courier` | `courier`, `couriernew`, `liberationmono`, `mono` |
| `symbol` | `symbol` |
| `zapfdingbats` | `zapfdingbats`, `dingbats` |

Matching strips any PDF subset prefix (`ABCDEF+FontName` → `FontName`),
lowercases, and removes spaces/hyphens/underscores before checking aliases —
so `Arial-BoldMT`, `Arial Bold`, and `ARIAL_BOLD` all resolve the same way.

## Style detection

Independent of family matching: `"bold"` in the (lowercased, stripped) name,
or the name ending in `"bd"`, sets the `B` style bit. `"italic"` or
`"oblique"` in the name sets the `I` bit. Both can apply (`"BI"`).

## What happens to a font with no core equivalent

**It silently falls back to `helvetica`**, with whatever bold/italic style
bits were still detected from the name. No warning is emitted at generation
time — `dockit codegen`'s receipt says nothing about font substitutions, ever.
This is the single most common cause of a low `--verify` similarity score,
and the fix is not automatic:

1. Look at the source document's actual fonts (a PDF inspector, or the
   `font.name` values in the docpack's `pages/NNNN.blocks.json`) to see what
   was actually embedded.
2. If it's a genuinely different typeface (a serif book font not named
   anything like "Times", a display/script font, a CJK font), there is no
   core-font equivalent and the generated PHP will always look different in
   that respect — decide whether that's acceptable, or hand-edit the
   generated file to use a custom embedded font (TCPDF supports this via
   `addTTFfont`; FPDF via `AddFont`) after generation. `dockit codegen` does
   not do this for you.
3. If it *should* have matched (e.g. a font genuinely named `"Calibri"`,
   which isn't in the alias table above), that's a real gap in `map_font` —
   note it, and either add the alias upstream or manually correct the
   `SetFont` calls in the generated file.
