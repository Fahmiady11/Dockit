# The six strategy kinds

From `dockit.fields.strategies` (`KINDS`). Confidence values are the ceiling
a strategy can report — actual resolution still requires clearing
`--threshold` (default 0.6).

## `regex` — confidence 0.97

Runs against a page's markdown text (`ctx.page_text(n)`), multiline. The
first capture group is the value, or the whole match if there are no groups.
Optional `page` hint: an integer, `"first"`, `"last"`, or `"any"` (default —
searches every page in document order, first match wins).

```json
{"regex": "(?:Invoice|Faktur)\\s*(?:No\\.?|#)\\s*[:\\-]?\\s*([A-Z0-9\\-/]+)"}
```

Highest confidence because a matching regex is unambiguous by construction —
if it matches, it matches exactly what you asked for.

## `anchor` — confidence 0.92 (same block) or 0.82 (neighbouring block)

Finds a block whose text contains the anchor label (case-insensitive), then
looks for the value either on the same line right after the label (`dir:
"right"` only — same-block confidence 0.92), or in a neighbouring block in
the given direction (`right`, `below`, `left`, `above` — confidence 0.82).
"Neighbouring" is geometric: the nearest block whose bbox sits on the correct
side and overlaps vertically (for left/right) or starts below/above
(for below/above).

```json
{"anchor": "Total", "dir": "right", "page": "last"}
```

Use this when the value is not on the same text line as its label — a common
form layout where "Tax ID:" is one block and the actual ID sits in an
adjacent table cell or a block to its right.

## `table_cell` — confidence 0.9

Scans every detected table for a row containing `row_contains` (substring,
case-insensitive), then returns the cell at `col` (supports negative
indexing, e.g. `-1` for last column).

```json
{"table_cell": {"row_contains": "Total", "col": -1}}
```

## `table_with_header` — confidence 0.9

Finds the first detected table whose header row contains every string in the
list (case-insensitive substring match against each header cell), and returns
its full row set (as `type: "table"`, no per-cell coercion).

```json
{"table_with_header": ["Description", "Qty"]}
```

## `bbox` — confidence 0.75

Returns the text of every block that falls within an explicit
`[x0, top, x1, bottom]` rectangle on a given `page` (default 1), joined in
reading order. Use this only when you already know the exact geometry of a
field on a fixed-layout document type (e.g. a government ID card template
where the photo and fields sit at known coordinates) — it does not adapt at
all if the layout shifts.

```json
{"bbox": [400, 80, 560, 110], "page": 1}
```

## `page_label` — confidence 0.7

Matches against the manifest's `toc` (first heading per page), not page
content. Useful for a field that *is* the document's title or a section
label rather than a value near one.

```json
{"page_label": "invoice"}
```

Lowest built-in confidence, since it depends entirely on the document having
a matching heading in the first place, and says nothing about the value
itself beyond returning the heading text.

## Order of preference

`regex` > `anchor` (same block) > `table_cell`/`table_with_header` >
`anchor` (neighbour) > `bbox` > `page_label`. List strategies for a field in
roughly this order: try the sharpest tool first, fall back to broader ones.
