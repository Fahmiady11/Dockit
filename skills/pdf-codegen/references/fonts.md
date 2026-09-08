# Font mapping

`dockit.codegen.fonts.map_font(font)` maps one block/run/cell **font
record** (not a name string) to a PDF core font family plus a style string
(`''`, `'B'`, `'I'`, or `'BI'`), returning `(family, style, warning)`. Core
fonts are the only ones guaranteed available in every PDF viewer with no
embedding, which is why both generators target them rather than trying to
embed the source document's actual font files.

## Structured fields come first

A v4+ font record carries its own `family`, `bold`, and `italic` fields,
checked before the embedded PDF name:

- **Family** matching tries `font["family"]` first — lowercased, with
  spaces removed, nothing else stripped — against the alias table below.
  This is the *primary* path whenever the record has a `family` value at
  all. Only if no alias matches the family does matching fall back to the
  embedded name (`font["name"]`), which is normalised differently: its
  subset prefix is stripped at the `+` (`AAAAAV+Garamond-Bold` →
  `Garamond-Bold`), then it is lowercased with spaces, hyphens **and**
  underscores all removed. If neither the family nor the embedded name
  matches any alias, the family falls back to `helvetica` and `map_font`
  returns a warning.
- **Style** comes straight from the record's own `bold`/`italic` booleans
  whenever either key is present on the record at all — not from
  substring-sniffing the name. See "Style detection" below for what
  happens when neither key is present.

## The mapping table

| Canonical family | Recognized aliases (case/space/hyphen/underscore-insensitive substring match) |
| --- | --- |
| `helvetica` | `helvetica`, `arial`, `liberationsans`, `sans` |
| `times` | `times`, `timesnewroman`, `liberationserif`, `serif` |
| `courier` | `courier`, `couriernew`, `liberationmono`, `mono` |
| `symbol` | `symbol` |
| `zapfdingbats` | `zapfdingbats`, `dingbats` |

Aliases are checked as a case-insensitive substring of whichever normalised
candidate reached them (see "Structured fields come first" above for which
normalisation applies to `family` versus the embedded name) — so, via the
embedded-name path, `Arial-BoldMT`, `Arial Bold`, and `ARIAL_BOLD` all
resolve the same way.

## Style detection (pre-v4 fallback only)

Only used when the font record has neither a `bold` nor an `italic` key.
Independent of family matching: `"bold"` in the (lowercased, stripped) name,
or the name ending in `"bd"`, sets the `B` style bit. `"italic"` or
`"oblique"` in the name sets the `I` bit. Both can apply (`"BI"`).

## What happens to a font with no core equivalent

**It falls back to `helvetica`**, with whatever bold/italic style bits were
detected (from the record's own booleans, or the name heuristic). This is
no longer silent: `map_font` returns a non-`None` warning string,
`<family> -> helvetica (core-font fallback)` (`<family>` is the record's
`family` if it has one, else the embedded name, else `unknown`), and every
codegen path that calls `map_font` collects that warning onto the receipt's
`warnings` array, deduped so a repeated fallback is reported once. Check the
receipt before debugging anything else — this is the single most common
cause of a low `--verify` similarity score, and the fix is not automatic:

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
