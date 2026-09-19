# Design: docx-layout that generalises -- deterministic fonts, selective frames, a held-out gate

Status: approved, not implemented
Date: 2026-09-18
Branch: `dockit-implementation`

## 1. Purpose

Every new corpus document has cost a session of hand-written gates:
`tes11` three fixes, `tes12` seven. Each fix answers one shape the IR read
wrong or one box that was exactly as wide as its own line. That is
accumulation, not generalisation, and the user's question was the right
one: "sangat melelahkan jika setiap pdf harus train."

The defects of the last two sessions fall into two classes, and both are
architectural rather than per-document:

1. **Width.** A docpack bbox is the ink of the SOURCE's face; the box a
   reader wraps in is the advance width of whatever face it substitutes.
   Segoe UI rendered as Noto Serif was 9.6% wider on `tes12` word for
   word; every one of `FIT_MARGIN_PT`, `slack`, `overhang`, the negative
   right indent and the run underline is a defence against this one
   unknown. The unknown is removable: put the face, or a metric clone of
   it, or a known fallback, INTO the file.
2. **Position.** docx-layout places everything by flow: each block's
   `space_before` is measured from the block before it, so every lead,
   break carrier and clamp accumulates down the page (`tes12` page 2:
   +7pt by the foot, a 1pt line pushed onto a third page), and any shape
   the IR reads as a single column but which is not a vertical stack
   (a legend beside a signature block) needs a gate of its own to be
   placed at all. Commercial converters do not flow what they cannot
   read: they anchor it to the page.

This design keeps `docx-layout` -- the same emitters, the same IR, the
same gates -- and adds three things under it: deterministic fonts with
per-run width fitting (§3), a frame fallback for what the flow cannot
place (§4), and a docx-layout metric with a held-out corpus that says,
in a number, whether the converter got more general or merely learnt one
more document (§5).

Reader target: Word AND LibreOffice, both must be right. Priority
(revised 2026-09-19): a document that FLOWS -- one that can serve as a
template, where content that grows pushes what is below it -- outranks
one that merely looks like the source. Page-anchored frames were the
first answer to §4 and were withdrawn on that ground: a frame anchored
to the page stays put when the text above it grows. Fonts may be
embedded when their licence allows.

## 2. Scope

In: `ingest` (font extraction to the docpack), `convert/docx.py` and a
new `convert/fonts_embed.py`, `convert/docx_layout.py` (frame gate and
emitter), `tests/fidelity/` (docx metric, baselines, held-out report).

Out: removing any existing gate (candidates are recorded after
measurement, §6); html and codegen; scanned/OCR pages (no face is known
there -- tier 3 only); DrawingML text boxes (used only if the spike in
§6 fails).

## 3. Fonts and width

New module `convert/fonts_embed.py`; `docx.declare_fonts` extended; a
new ingest step.

### 3.1 Ingest: keep the face

`dockit ingest` extracts each embedded font program (`FontFile2`,
`FontFile3`) to `docpack/fonts/<family>[-Bold][-Italic].ttf` with its
`ToUnicode` map. A CID subset's cmap is rebuilt from `ToUnicode` with
fontTools so the file is a usable TrueType, not a bag of glyph ids.
Recorded in the manifest under `fonts: [{family, file, glyphs,
ascii_coverage, fs_type, licence}]`. A pack without `fonts/` (older
packs, scans) behaves as today.

### 3.2 Three tiers, in order, per family the runs use

1. **The source's own face**, when it is free to embed: its family is
   on the whitelist (Noto*, Liberation*, DejaVu*, Open Sans, Source
   Sans/Serif/Code, Roboto, Lato, Carlito, Caladea, Selawik, Gelasio,
   EB Garamond, Playfair Display, Montserrat, Cinzel -- OFL/MIT/Apache
   families; the list lives in `fonts_embed.py` and is extended by
   evidence), AND `OS/2.fsType` is 0 (installable), AND the subset
   covers >= 90% of printable ASCII (a subset with fewer glyphs shows
   boxes the moment a user types a letter it lacks; such a face falls
   to tier 2/3).
2. **A metric-compatible free clone shipped with dockit** under
   `vendor/fonts/`: Segoe UI -> Selawik, Calibri -> Carlito, Cambria ->
   Caladea, Arial/Helvetica -> Liberation Sans, Times -> Liberation
   Serif, Courier -> Liberation Mono, Georgia -> Gelasio. The clone is
   embedded UNMODIFIED under the source face's `w:name`. A Word that has
   the real face uses it; one that does not, and LibreOffice, use the
   embedded clone; all three set the same advance widths.
3. **The class fallback**, Noto Sans / Noto Serif / Noto Sans Mono
   (shipped, embedded under the FALLBACK's own name, every `w:rFonts`
   that named the source family rewritten to it), PLUS per-run width
   fitting: for each run, `ratio = source ink width / width of the run's
   text in the fallback` (fontTools `hmtx`, the same measurement the
   `webfonts` table was built from); written as `w:w` (character
   scaling, whole percent) with the remainder as `w:spacing` (twips per
   character). Because the fallback is IN the file the substitute is the
   same in Word and LibreOffice, so the ratio is exact rather than a
   guess about the reader's machine. The 0.5% tolerance decides whether
   a fit EXISTS; whenever one does, both `w:w` and `w:spacing` are
   written, a 100 and a 0 included, so a style's own scaling or
   tracking is not added on top of the measured one.

The name is decided per plan, not per document. Tier 1 and 2 set the
source's widths, so the source name is right for them: a reader that
has the real face and prefers it loses nothing. Tier 3 does not set the
source's widths -- its runs are scaled for the fallback's advances --
and Word prefers an INSTALLED face of a name over an embedded one, so
under the source name every Windows Word would set Segoe UI runs in real
Segoe UI at the 87-90% the fits chose for Noto Sans. Under the
fallback's own name the face the fit was measured against is the face
every reader sets.

Bold/italic: a tier-1 subset that lacks a cut gets the synthetic one
(as today). Tier 2/3 clones ship all four cuts; a document embeds only
the cuts its runs use (regular always, as the cut a fit falls back to).

### 3.3 Embedding mechanics

`word/fonts/<n>.odttf` = the TTF with its first 32 bytes XORed against
the font key GUID; `<w:font w:name=...><w:embedRegular r:id w:fontKey
w:subsetted="0"/>` (and `embedBold`/`embedItalic`/`embedBoldItalic`);
`word/_rels/fontTable.xml.rels`; `w:embedTrueTypeFonts` in
`settings.xml`. `declare_fonts` keeps writing `w:altName`/`w:family`
for a face no tier could embed, and runs BEFORE `embed_fonts` so the
`w:embed*` children land on the entry that already carries them. One
part per FILE: two families that plan the same file (Arial and
Helvetica -> Liberation Sans; two tier-3 families -> Noto Sans) share
it, each entry carrying the part's one `fontKey`. Size, measured on the
corpus with every cut of every family embedded and one copy per family:
0.9-3.8 MB (tes9, a 23 KB pdf with six families, 16 parts, 3.8 MB;
tes12 3.3 MB). Trimmed to the cuts the runs use and one part per file:
0.45-2.8 MB (tes9 0.98 MB, 4 parts; tes12 1.25 MB, 5 parts; tes11
0.45 MB; the 2.8 MB is `tes`, 2.2 MB of which is its images). A full
Noto or Liberation cut is 300-650 KB, so a document costs ~0.4 MB per
distinct cut it uses, not the "+100-400 KB per document" first
estimated.

### 3.4 What this does to the existing width defences

Nothing is removed. `FIT_MARGIN_PT`, `slack`, `overhang`,
`page_edge_right_indent`, `_rule_is_the_texts_own` stay as the guard for
a pack without fonts and for a face no tier covers. With a face
embedded they simply never fire.

## 4. What the flow cannot place: rows and page furniture

Same emitters (`_emit_paragraph`, `_emit_table`, the kv and columnar
tables); the change is the CONTAINER the flow puts them in. Two shapes
defeat a plain top-to-bottom flow, and each has a template-native
container that Word and LibreOffice both reflow:

### 4.1 Items printed abreast -> one 1xN row

A one-column section (or a run of items inside one column) whose items
share a band and clear each other in x -- three signature labels on
one baseline, a legend beside a signature stack -- is one ROW of the
page, and a row is a borderless 1xN table: each item in its own cell,
cells grow with their content, and the row pushes what is below it.
`_paragraph_rows` (pairs) and the table-anchored `_image_rows` are
this shape for N = 2; `_abreast_rows` generalises it: a maximal run of
consecutive paragraph items, each sharing a band with the previous
(`_beside_image`'s test, overlap >= 0.8 of the shorter) and disjoint in
x, no taller than `SHORT_SECTION_MAX_HEIGHT_PT`, becomes one row with
N partners ordered by x. Boundaries at the gutter midpoints
(`_open_column_frame`); the last cell takes the page margin as room
when its ink reaches the column's edge (the `overhang` rule); each cell
flows from the band's top less the tallest first lead
(`_short_band_lead`). A cell is a real Word cell: a longer name wraps
inside it rather than overprinting its neighbour.

Page-anchored frames (`w:framePr vAnchor="page"`) are NOT used for
this: measured on tes12 they place the items exactly, and a frame is
exactly what does not move when the paragraph above it gains a line.

### 4.2 Items in the page's edge zones -> the section's header/footer

An item lying wholly inside the top or bottom `EDGE_ZONE_FRACTION` =
0.06 of the page ('Hal 1 dari 2', 'Powered by TCPDF', a repeated
header) never flowed in the source and is page furniture. docx-layout
already opens one Word section per page; that page's section(s) get
their own header/footer (`is_linked_to_previous = False` on every
section of the page, so whichever section a reader consults for the
page's furniture, it is the same), holding the item's text at the
item's own x (left indent from the page's left margin), always
left-aligned -- the indent pins it, so a right-aligned page number
whose substitute face grows takes the margin rightwards, not the
column leftwards -- with `header_distance` / `footer_distance` set
from the item's own edge: `footer_distance` = page height - item
bottom, `header_distance` = item top less the exact-line lead (the
box's top, so the ink lands at the item's top). Two items sharing a
band in the zone are one 1xN row there too (§4.1's container), and a
rule under a header line is that paragraph's bottom border, as it
would be in the body. The BODY's top and bottom margins are then derived from
the body's own content (the edge items excluded), so the furniture
lives inside the margin the way Word expects and the flow never has to
reach it.

A footer whose text is a prefix ending in a page word (`Hal`,
`Halaman`, `Page` -- 'Halaman/ Page : 2/2' included), then `N`, a
separator (`dari|of|/`) and `M` (`_PAGE_NUMBER`) is written with
`PAGE` and `NUMPAGES` fields in place of the two numbers, so a
template that grows a page still numbers itself.
Any other text is copied verbatim.

### 4.3 What is not changed

Prose, key/value, tables, columnar grids in a stack, and native
two-column sections flow as today. Nothing inside a table cell is
touched. `_paragraph_rows` and the table-anchored `_image_rows` stay
(`_abreast_rows` subsumes the pair case only when the measurement in
§5 shows it places those documents at least as well). Order (amended
2026-09-19, measured in Task 2): `_abreast_rows` runs FIRST and
`_paragraph_rows` sees only what it leaves. The pair path scans two
items at a time and has no notion of a longer run; run first over
three labels on one baseline it greedily pairs the first two and
leaves the third alone, which is the defect §4.1 exists to fix. A run
of exactly two is never claimed by `_abreast_rows`, so the pair path's
behaviour on pairs is unchanged.

### 4.4 Existing gates

The signature gates and `band_rules` stay in this phase. After §5 has
measured phase 2, any gate whose documents the rows and footers place
at least as well is listed in the handoff as a removal candidate. Not
removed here.

Phase 2 measurement (2026-09-19): the candidate list is EMPTY.
`_paragraph_rows` was disabled in a scratch worktree and the corpus
gate run: tes12 fails it (mean_dy 2.01 -> 2.61, extra_wraps 5 -> 7;
its three signature pairs are runs of two, which `_abreast_rows` never
claims, so the flow sets them one under the other); the other eleven
documents, tes7 included, measure identically because only tes12
reaches the pair path at all. `_abreast_rows` fires on no corpus and
no held-out document -- every three-abreast run in those documents is
read by the IR as a columnar or signature section and never reaches a
single column -- so no signature gate or `band_rules` entry can yet be
shown to be placed at least as well by a row. The signature gates and
`band_rules` were not measured separately.

## 5. Metric and held-out corpus

### 5.1 `tests/fidelity/docx_metrics.py`

Per document: convert to docx-layout, render with `soffice --headless
--convert-to pdf`, read words with pdfplumber, and against the source:

| metric | meaning |
| --- | --- |
| `pages` | rendered page count vs the source's (must be equal) |
| `mean_dx`, `mean_dy`, `p95_dy` | over words unique by (page, text) present in both: mean and 95th percentile of the absolute offset, pt |
| `extra_wraps` | source words that in the render start a new line relative to the previous word where the source did not -- the wrap count |
| `matched` | share of source words found in the render (lost or split text) |

Without `soffice` the metric is skipped with a note, as the report's
php panels are.

### 5.2 Baselines and the regression test

`tests/baselines/<doc>.docx.json` for the twelve corpus documents,
re-pinned after phase 1 and after phase 2.
`test_docx_layout_does_not_regress` fails when `pages` rises,
`mean_dy` or `mean_dx` rises by more than 0.5pt, `extra_wraps` rises,
or `matched` falls by more than 0.02. `mean_dx` is gated because width
fitting moves words along x and nothing else here would see it
(holdout13 went 9.99 -> 4.01 on dx alone).

### 5.3 Held-out

`example_holdout/`: 20-30 PDFs from the target domain (SIAKAD
transcripts, certificates, letters), supplied by the user. NEVER used
to motivate a fix; only measured. `bin/fidelity-report --holdout`
prints the table and a pass rate, a document passing when `pages` is
equal AND `mean_dy` < 3pt AND `extra_wraps` = 0 AND `matched` > 0 (the
metric compares only words unique on their page; a document with none
-- holdout29, one word 22 times -- has a `mean_dy` of 0 over nothing
and must not pass on it). When a held-out
document shows a shape someone wants to fix, that document MOVES to the
corpus and the held-out set shrinks by one; the two sets never overlap.

### 5.4 Phase gates

Phase 1 (fonts) is kept when the corpus does not regress AND held-out
`extra_wraps` falls. Phase 2 (frames) is kept when the corpus does not
regress AND the held-out pass rate rises. A phase that fails its gate is
reverted, not rescued with another gate -- that is the per-document
training this design exists to end.

Phase 1 outcome (2026-09-19): the corpus did not regress (tes2, tes4,
tes6 improved) and held-out `extra_wraps` stayed 606 -> 606 -- a null
result, not a failure: every held-out family resolves to the very file
fontconfig on the measuring machine already substituted (tier 2a
Liberation/DejaVu, or tier 3 Noto where LibreOffice's fallback was
already Noto), so the phase could not move those renders. Kept
PROVISIONALLY on the corpus evidence. Revert condition: when a held-out
document with a proprietary face (Calibri, Cambria, Segoe UI, Georgia)
is added and measured, the phase is reverted if that document's
`extra_wraps` does not fall.

Phase 2 outcome (2026-09-19, rows and page furniture in place of
frames): KEPT. The corpus did not regress (14 passed; tes2 3 -> 2
pages, extra_wraps 1 -> 0, matched 0.977 -> 0.995; tes12 3 -> 2 pages,
matched 0.972 -> 0.991; the other ten identical) and the held-out pass
rate rose: 8 -> 9 on the 29 documents present (holdout31 now passes:
5 -> 4 pages, extra_wraps 1 -> 0), 9/29 against the 8/31 reference.
Five held-out documents lost a page (holdout03 5 -> 4, holdout04
2 -> 1, holdout12 5 -> 4, holdout22 3 -> 2, holdout31 5 -> 4), none
gained one; held-out `extra_wraps` 363 -> 361 on those 29. Two
caveats the number does not show: the held-out set shrank from 31 to
29 (holdout27 and holdout28 are no longer in `example_holdout/`, both
previously failing, 243 of the 606 wraps), and the whole gain comes
from the page furniture -- `_abreast_rows` fires on no corpus or
held-out document. Small movements against: the footer line renders
1.2-1.7pt above the source (holdout07/08/09/25 mean_dy up to +1.3pt
over a handful of unique words, all still under the 3pt bar);
holdout12 and holdout13 each gain one wrap. Baselines re-pinned
(667caae, tes2 only; tes12 in f45101d).

## 6. Order, spikes, testing

### 6.1 Spikes first (throwaway, half a day)

1. Does LibreOffice use an embedded font for the `w:name` it is declared
   under when the file is a different family (Selawik under "Segoe UI")?
   Embed by hand into today's `tes12` docx, render, `pdffonts`. If not:
   tier 2 embeds the clone under its OWN name and rewrites `w:rFonts` to
   it (Word on Windows then loses the real face; widths still match).
2. (Historical -- answered True on both readers on 2026-09-19, then
   withdrawn with §4's revision; kept for the record.) Do `w:framePr`
   and `w:tblpPr` relative to the page render at the same position in
   LibreOffice and Word? One hand-written docx, two renders
   (the user opens the Word one). If LibreOffice misplaces them, frames
   fall back to DrawingML `wps:txbx` through the existing `_anchor_frame`
   mechanism.

### 6.2 Order (historical: written for the frame design §4 replaced; `_frame_item` was never built)

spikes -> phase 1 (ingest font extraction -> `fonts_embed` tiers ->
`declare_fonts` embedding -> per-run `w:w`/`w:spacing`) -> pin docx
baselines -> phase 2 (gate + `_frame_item`) -> re-pin -> held-out
report. Each phase follows the repo's TDD workflow and the
designer/developer/QA passes of
`2026-09-18-dockit-role-agents-design.md`.

### 6.3 Tests (historical: `_section_needs_frames` / `framePr` / `tblpPr` tests belong to the withdrawn frame design; the phase's tests are in §4.4 and `tests/test_convert_docx_layout.py`)

Unit, no soffice: font extraction from a fixture PDF (fontTools opens
the result; every `ToUnicode` character is in the cmap); whitelist and
`fsType` decisions; odttf obfuscation round-trips; `w:w`/`w:spacing`
from a ratio (1.0 writes nothing; 0.93 writes `w:w="93"` plus the
remainder); `_section_needs_frames` (a vertical stack -> False; two
items sharing a band -> True; an edge-zone item -> True; a cell's
content -> False); `framePr`/`tblpPr` attributes from a bbox less the
lead; the flow separator's height. Integration, skipped without
soffice: `tes12` at 2/2 pages with `extra_wraps` 0; the corpus
baselines.

### 6.4 Risks, stated (historical: the `w:framePr` risk is moot -- no frame is written)

- File size (+100-400 KB per document).
- A tier-1 subset lacks glyphs the user later types; mitigated by the
  90% ASCII rule, and by tier 2/3 shipping complete fonts.
- Licence: only OFL/MIT/Apache families are ever embedded; Segoe UI,
  Calibri and the other proprietary faces never are, whatever the PDF
  carried.
- `w:framePr` is ignored inside a table cell; the gate never frames cell
  content.
- Both spikes may fail; each has a named fallback above.
