# Schema authoring

A schema is a JSON object with a `name`, an optional `description`, and a
`fields` map. Each field declares a `type` and an ordered list of
`strategies`. `dockit fields` tries each strategy in order and stops at the
first that both resolves and clears `--threshold` (default 0.6).

```json
{
  "name": "invoice",
  "description": "Commercial invoice: number, date, vendor, total, line items.",
  "fields": {
    "invoice_no": {
      "type": "string",
      "strategies": [
        {"regex": "(?:Invoice|Faktur)\\s*(?:No\\.?|#)\\s*[:\\-]?\\s*([A-Z0-9\\-/]+)"},
        {"anchor": "Invoice No", "dir": "right"}
      ]
    },
    "total": {
      "type": "money",
      "strategies": [
        {"anchor": "Total", "dir": "right", "page": "last"},
        {"table_cell": {"row_contains": "Total", "col": -1}}
      ]
    },
    "line_items": {
      "type": "table",
      "strategies": [{"table_with_header": ["Description", "Qty"]}]
    }
  }
}
```

## Field types

From `dockit.fields.coerce.TYPES`: `string`, `int`, `money`, `date`, `table`.

- `string` — stripped as-is.
- `int` — digits (and a leading `-`) extracted and parsed; raises if none found.
- `money` — returns `{"amount": float, "currency": str|None, "raw": str}`.
  Handles both `1.234,56` (European/Indonesian) and `1,234.56` (US) decimal
  conventions by inspecting which separator appears last; `Rp 1.250.000`
  (all-dot thousands separators, no comma) is recognized as an integer
  amount, not a broken decimal.
- `date` — returns an ISO `YYYY-MM-DD` string. An already-ISO input is parsed
  directly (never re-interpreted via day-first heuristics, which can swap
  month and day on an unambiguous string). Anything else goes through
  `dateutil.parser.parse(dayfirst=True, fuzzy=True)`.
- `table` — the raw list of rows, no coercion.

A value that fails to coerce to its declared type (e.g. a `date` field's regex
capturing something unparseable) is treated as if that strategy had not
matched at all — extraction moves on to the next strategy rather than
crashing.

## Writing strategies

Order strategies from most to least specific. A tight regex anchored to a
label you've actually seen in this document type is worth trying before a
generic anchor search, because `regex` carries the highest built-in
confidence (0.97) and, when it matches, is the most precise. See
[strategies](references/strategies.md) for the full list of six kinds with
worked examples and their confidence values.

## Scaffolding a first draft

`dockit schema-new <docpack> -o schemas/mine.json --name my-type` proposes a
draft from a sample document: every line shaped like `Label: value` becomes a
candidate field (guessing `date` or `money` type from the value's shape,
`string` otherwise), and every detected table becomes a `table_with_header`
field keyed on its first two header columns. The output is deliberately
loose — broad regexes, generic anchors — and meant to be tightened by hand,
not relied on directly. Give it a second, structurally different sample of
the same document type before trusting any field; a schema tuned against one
document tends to overfit to that document's exact wording.
