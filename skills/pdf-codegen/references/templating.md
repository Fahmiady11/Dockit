# Turning a flow-mode file into a template

`--mode flow` output is the right starting point for a reusable template
(fill-in-the-blanks PHP you'll run again with new data), because it already
uses relative positioning (`MultiCell(0, ...)` — full width, library-managed
wrapping) rather than every block pinned to its exact source coordinates.
`--mode absolute` output is much harder to template usefully: editing one
value's length shifts nothing else, so the rest of the page stays frozen at
its original positions and starts overlapping or gapping.

## The manual process

1. Generate with `--mode flow`:

       dockit codegen <docpack> --target tcpdf --mode flow -o invoice_tpl.php

2. Find the literal values that should vary per invocation — the PHP string
   arguments to `MultiCell(...)` (or `Cell(...)` for a table row). These are
   plain single-quoted PHP string literals, easy to grep for: an invoice
   number, a date, a customer name, a line-item table's row data.

3. Replace each one with a PHP variable, and add a small config block near
   the top of the file so the values are declared in one place:

   ```php
   // Fill these in per invoice:
   $invoice_no = 'INV-2026-0412';
   $invoice_date = '2026-04-12';
   $vendor = 'Acme Supplies';
   ```

   then change the corresponding call sites from the literal to the
   variable, e.g. `$pdf->MultiCell(0, 15.4, 'INV-2026-0412', 0, 'L');`
   becomes `$pdf->MultiCell(0, 15.4, $invoice_no, 0, 'L');`.

4. For a repeating structure (a line-items table), replace the generated
   per-row `Cell(...)` calls with a `foreach` over an array of rows built
   from real data, keeping the same width/border/height arguments the
   generator used so the visual result doesn't shift:

   ```php
   foreach ($line_items as $row) {
       foreach ($row as $i => $cell) {
           $pdf->Cell($widths[$i], 18, $cell, 1, 0, 'L');
       }
       $pdf->Ln(18);
   }
   ```

## What dockit does not do for you

`dockit codegen` has no `--templatize` flag and no notion of "which blocks
are dynamic" — the IR it builds (`dockit.codegen.common.build_ir`) treats
every block as a literal value to render, because it has no way to know
which values in a single source document are meant to vary versus which are
fixed boilerplate (a company name is a literal in the sample; whether it's
also a literal in the *template* depends on whether every future document
shares that same vendor). Templating is inherently a step that needs a human
(or a model) to look at the sample document and decide which values are
per-document data — treat generated `flow`-mode output as the drafting
surface for that decision, not a finished template.

## Why `absolute` mode resists this

`absolute`-mode `SetXY`/`Cell` calls are computed from the source document's
exact bounding boxes. Substituting a longer or shorter value changes nothing
about the following calls' `SetXY` coordinates — they were baked in from the
original layout, not derived from where the previous call left off. Use
`absolute` mode only when you want an exact visual replica of one specific
document, and generate a fresh `flow`-mode file instead if what you actually
want is a template.
