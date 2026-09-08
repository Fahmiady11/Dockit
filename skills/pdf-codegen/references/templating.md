# Turning a document into a reusable template

    dockit codegen <docpack> --target {tcpdf,fpdf} --mode template -o invoice_tpl.php

`--mode template` is a dedicated PHP emitter for exactly this job: it groups
the page's text runs into visual rows, infers each row's alignment, and
writes a **fully flowing** file — `Cell` chains and `Ln()` gaps, never
`SetXY`/`SetX` — so that editing one value's length re-centres the row
instead of leaving everything after it frozen at its original coordinates.
It is the mode to reach for whenever the end goal is "a file someone will
edit and rerun with new data," not a one-off replica.

Like the other modes, it is single-record: the config block (and any
`--fields` declarations) are written once near the top of the file, and
there is no `foreach` — one run of the generated PHP produces one document.

## The config block

Every generated file opens with a small named block of values measured off
the source page:

```php
$mar_side  = 25.06;   // mm
$mar_top   = 18.90;   // mm
$p_width   = 330.03;  // mm
$p_height  = 215.05;  // mm
$r_width   = $p_width - ($mar_side * 2);
$linesize  = 5.33;    // mm
$border    = 0;
$d_font    = 'helvetica';
$d_size    = 15.12;   // POINTS, not mm
```

`$mar_side`/`$mar_top` are the minimum x/y any text run was found at;
`$p_width`/`$p_height` are the page's own measured size; `$r_width` is the
usable row width row cells are laid out against; `$d_font`/`$d_size` are the
**modal** font (the face most runs share), so most `SetFont` calls in the
body can reference the variable instead of restating a literal, making the
whole document's face editable in one place.

**Every value here is millimetres except `$d_size`.** TCPDF and FPDF both
take font size in points no matter what unit the rest of the document is
constructed in, and the generator's own comment on that line — `// POINTS,
not mm` — exists so an editor doesn't "fix" it into the wrong unit.

## Text rows vs. chain rows

A visual row that is a single piece of text (a heading, a centred caption)
becomes one full-width `Cell` against `$r_width`, using the row's inferred
alignment:

```php
$pdf->Cell($r_width, 4.91, 'Terakreditasi Baik Sekali, ...', $border, 1, 'C');
```

A row made of several runs side by side (a two-signature line, a label next
to a value) becomes a chain: one `Cell` per piece at its own measured width,
with a blank spacer `Cell` for the gap between pieces, and only the *last*
cell in the chain carries the line-break flag:

```php
$pdf->Cell(19.44, 5.84, 'DEKAN', $border, 0, 'L');
$pdf->Cell(194.17, 5.84, '', $border, 0, 'L');
$pdf->Cell(22.58, 5.84, 'REKTOR', $border, 1, 'L');
```

A table is emitted the same way — a `Cell` chain per table row with `Ln()`
between rows — with no `SetX`, since in a flowing document the cursor is
already back at the left margin after each `Ln()`. A table whose text is
already present in the page's own text stream is skipped entirely, exactly
as `absolute` mode skips it, so the same content isn't duplicated.

## The anchoring caveat

The file flows: vertical position always comes from accumulated `Ln()`
gaps, never a coordinate, so there is no `SetXY` (and no `SetX`) anywhere in
the output. That is what makes edits safe by default — but a source
document sometimes has a block that was positioned with unusual intent (a
signature block pushed to the bottom of the page, say), and flowing content
naturally cannot preserve that on its own. Wherever the gap above a row is
unusually large, the generator marks the seam:

```php
// anchored in source at y=190.30mm
```

That comment is not itself a fix — it is a flag. If a page reflows badly
after an edit, these are the seams to check first; pin the row with
`$pdf->SetY(...)` if it genuinely needs to stay at a fixed position.

## `--fields`: binding values to variables

    dockit codegen <docpack> --target fpdf --mode template --fields schema.json -o out.php

Pass a field schema (the same kind `doc-extract` resolves) and the
generator will try to bind each resolved field's value to a declared PHP
variable instead of emitting it as a literal, when that value's text
matches **exactly one** run on the page (whitespace-trimmed, never a
substring match). A field that binds gets a declaration at the top of the
file:

```php
// Fill these in per document:
$nama = 'ANDI SULISTIAWATI';
```

and every place that text appeared is replaced with `$nama` instead of the
literal string. A field that doesn't bind cleanly is left as a literal and
reported on the receipt instead:

| Warning | Meaning |
| --- | --- |
| `field <name>: value matches N runs; left as a literal` | The value occurs more than once; pick the occurrence by hand. |
| `field <name>: value not found in page text; no placeholder emitted` | The field resolved from a table cell or slice, not from a text run. |
| `field <name>: value already bound to $<other>; left as a literal` | Another field's value already claimed this exact run text. |
| `field <name>: value is empty; no placeholder emitted` | The resolved value was empty after stripping. |

`--fields` only applies with `--mode template`; passing it with `flow` or
`absolute` is a `BAD_INPUT` error.

## Without a field schema

A document you have no field schema for still gets literals, not
placeholders — `--mode template` on its own always produces a runnable file
with every value written in, and that is still a useful starting point.
For that case, the manual route from before this mode existed still works:
generate, find the literal `Cell`/`MultiCell` string arguments that should
vary per invocation, and replace them by hand with a small config block of
your own:

```php
// Fill these in per invoice:
$invoice_no = 'INV-2026-0412';
$invoice_date = '2026-04-12';
$vendor = 'Acme Supplies';
```

then change the corresponding call sites from the literal to the variable,
e.g. `$pdf->Cell($r_width, 15.4, 'INV-2026-0412', 0, 'L');` becomes
`$pdf->Cell($r_width, 15.4, $invoice_no, 0, 'L');`. `dockit codegen` has no
notion of "which values are dynamic" beyond what `--fields` resolves for
you — deciding what should vary per document is inherently a step that
needs a human (or a model) looking at the sample and the schema together.
