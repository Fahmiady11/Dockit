# Example 2: extract invoice fields, then teach it the one that failed

`doc-extract` resolves named fields deterministically wherever it can, and
tells you exactly which ones it couldn't, so you only ever look at what's
actually ambiguous.

## Setup

```
uv run python examples/build_samples.py
export PATH="$PWD/.venv/bin:$PATH"   # after ./setup.sh, puts `dockit` on PATH
```

`examples/samples/invoice.pdf` is a 1-page invoice with an invoice number,
date, vendor, a two-line item table, and a total.

## Ingest and resolve against the bundled schema

```
dockit ingest examples/samples/invoice.pdf -o /tmp/dockit-examples/invoice
dockit fields /tmp/dockit-examples/invoice --schema schemas/invoice.json
```

```json
{"ok":true,"cmd":"fields","out":["/tmp/dockit-examples/invoice/fields.json"],
 "stats":{"resolved":5,"unresolved":0,"est_tokens_to_finish":0},
 "next":"all fields resolved"}
```

All five fields (`invoice_no`, `invoice_date`, `vendor`, `total`,
`line_items`) resolve on the first pass — this sample matches the bundled
schema's regexes. `fields.json` records, per field, the value, a
confidence, and its source (page, strategy, bbox):

```json
"total": {"value": {"amount": 1250.0, "currency": null, "raw": "1250.00"},
          "confidence": 0.97,
          "source": {"page": 1, "strategy": "regex", "bbox": null}}
```

## When a field doesn't resolve

Real invoices vary — a vendor label your regex doesn't expect, a layout
your anchor can't find. To see that path, weaken a copy of the schema so its
`vendor` strategy looks for a label ("Supplier") that this document doesn't
use (it says "Vendor:"):

```
uv run python -c "
import json
d = json.load(open('schemas/invoice.json'))
d['fields']['vendor']['strategies'] = [{'anchor': 'Supplier', 'dir': 'right'}]
json.dump(d, open('/tmp/dockit-examples/invoice-weak.json', 'w'), indent=2)
"
dockit fields /tmp/dockit-examples/invoice --schema /tmp/dockit-examples/invoice-weak.json \
  -o /tmp/dockit-examples/fields-weak.json
```

```json
{"ok":true,"cmd":"fields","out":["/tmp/dockit-examples/fields-weak.json"],
 "stats":{"resolved":4,"unresolved":1,"est_tokens_to_finish":41},
 "warnings":["unresolved: vendor"],
 "next":"read the slices named in fields.json"}
```

`fields.json`'s `slices` map names a file for every unresolved field:

```json
"slices": {"vendor": "/tmp/dockit-examples/invoice/slices/vendor.md"}
```

## Read the slice, learn the strategy

```
Read /tmp/dockit-examples/invoice/slices/vendor.md
```

```
# slice for field: vendor
type: string
hints tried: Supplier

<!-- page 1 block p0001_b02 -->
Invoice No: INV-2026-0412
Date: 2026-04-12
Vendor: Sevima Nusantara
```

The slice shows exactly the block dockit looked at and which hint it tried
— here, the label is "Vendor:", not "Supplier". Teach the schema the anchor
that actually works:

```
dockit fields-learn --schema /tmp/dockit-examples/invoice-weak.json \
  --field vendor --strategy '{"anchor":"Vendor","dir":"right"}' \
  --sample examples/samples/invoice.pdf
```

```json
{"ok":true,"cmd":"fields-learn",
 "out":["/tmp/dockit-examples/invoice-weak.json"],
 "stats":{"field":"vendor"},
 "next":"rerun `dockit fields` to confirm it resolves"}
```

`fields-learn` appends the new strategy after the existing ones (it's tried
last, only if nothing already there matches) and records the sample it came
from, so a bad generalisation stays traceable. Rerun to confirm:

```
dockit fields /tmp/dockit-examples/invoice --schema /tmp/dockit-examples/invoice-weak.json \
  -o /tmp/dockit-examples/fields-fixed.json
```

```json
{"ok":true,"cmd":"fields","out":["/tmp/dockit-examples/fields-fixed.json"],
 "stats":{"resolved":5,"unresolved":0,"est_tokens_to_finish":0},
 "next":"all fields resolved"}
```

The next invoice that uses this label costs nothing — the strategy is
already in the schema.

## No schema for this document type yet?

```
dockit schema-new /tmp/dockit-examples/invoice -o /tmp/dockit-examples/draft.json --name draft
```

```json
{"ok":true,"cmd":"schema-new","out":["/tmp/dockit-examples/draft.json"],
 "stats":{"fields":5},
 "next":"review and tighten the regexes before relying on it"}
```

Scaffolds a starter schema from a sample docpack. Review and tighten its
regexes before relying on it — it's a draft, not a finished schema.
