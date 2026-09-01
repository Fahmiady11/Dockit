---
name: doc-extract
description: Pulls named fields (invoice number, dates, totals, line items) out of a docpack using a JSON schema of deterministic rules, escalating only the fields it cannot resolve. Use when the user asks for specific values from a document rather than its whole text.
license: MIT
compatibility: Requires Python 3.14, the dockit venv (run ./setup.sh), and a docpack already produced by doc-ingest. No network access needed.
---

# doc-extract

Requires a docpack. If you don't have one yet, run the `doc-ingest` skill
first.

## The command

    dockit fields <docpack> --schema schemas/invoice.json -o fields.json

Bundled schemas live in `schemas/`: `invoice.json`, `receipt.json`,
`id-card.json`, `generic.json`. `-o` defaults to `<docpack>/fields.json` when
omitted.

## Reading the result

```json
{"resolved": {"invoice_no": {"value": "INV-2026-0412", "confidence": 0.97,
                             "source": {"page": 1, "strategy": "regex",
                                        "bbox": null}}},
 "unresolved": ["vendor_tax_id"],
 "slices": {"vendor_tax_id": "dp/slices/vendor_tax_id.md"},
 "stats": {"resolved": 8, "unresolved": 1, "est_tokens_to_finish": 210}}
```

Every resolved value carries `confidence` (0.6-0.97, gated by `--threshold`,
default 0.6) and `source` (the page and strategy that found it — `bbox` is
only populated when the strategy itself specified one; `regex`, `anchor`, and
`page_label` hits carry `bbox: null` there). A field below threshold, or one
whose value fails to coerce to its declared `type`, is not returned as
resolved — it falls to the next strategy in the list, and if none succeed it
lands in `unresolved`.

**For every unresolved field, read only the file named in `slices` — never
the document itself.** Each slice is a small hand-picked excerpt (roughly the
blocks that mention the field's anchor words or scored highest for its name),
capped at ~250 tokens, with a header naming the field, its type, and which
hints were tried. `stats.est_tokens_to_finish` is the sum of those slice
sizes — what it will cost to resolve everything that's left, if you read
every slice.

## After you resolve one by hand

Once you (a human, or a model reading a slice) work out the value and, more
usefully, *how* it was found, write that pattern back so the next document of
this type costs zero model calls for that field:

    dockit fields-learn --schema schemas/invoice.json --field vendor_tax_id \
      --strategy '{"anchor":"Tax ID","dir":"right"}' --sample invoice-042.pdf

The strategy is appended after any existing ones for that field (never
inserted ahead of a hand-written strategy) and recorded with `--sample` so a
strategy that overfits to one document can be traced back and removed later.
Then rerun `dockit fields` to confirm it actually resolves the field before
trusting it on the next document.

## A new document type

    dockit schema-new <docpack> -o schemas/mine.json --name my-doc-type

Scaffolds a draft schema from every `Label: value`-shaped line in the sample
docpack, plus one `table_with_header` field per detected table. Treat the
output as a first draft, not a finished schema — review and tighten every
regex before relying on it; the scaffolder deliberately guesses loosely
(string type by default, date/money only on an obvious pattern match).

## When it goes wrong

| Receipt code | What to do |
| --- | --- |
| `NOT_FOUND` on `--schema` | Check the path; list bundled ones with `ls schemas/` |
| `BAD_INPUT` on schema load | The schema JSON is malformed, or a field has no `type`/`strategies` — see [schema authoring](references/schema-authoring.md) |
| `BAD_INPUT` on `--strategy` (fields-learn) | Pass valid JSON, e.g. `'{"anchor":"Tax ID","dir":"right"}'` |
| Field resolves to the wrong value | Lower confidence but still above `--threshold` — raise `--threshold`, or make the regex more specific |
| Table field never resolves | See [tables](references/tables.md) — borderless tables need a different approach than ruled ones |

Details: [schema authoring](references/schema-authoring.md) ·
[strategies](references/strategies.md) · [tables](references/tables.md)

## Next

- Need the field values in a different shape? `dockit convert --to json
  --schema ...` emits this exact resolved-field structure instead of the
  document tree — see the `doc-convert` skill.
