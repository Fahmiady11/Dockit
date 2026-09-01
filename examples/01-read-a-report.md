# Example 1: read a report without loading it

The point of a docpack is that you almost never read the whole document.
This walks through ingesting a short report and pulling only what's needed.

## Setup

```
uv run python examples/build_samples.py
export PATH="$PWD/.venv/bin:$PATH"   # after ./setup.sh, puts `dockit` on PATH
```

This writes `examples/samples/report.pdf`, a 2-page digital PDF (a heading
and body paragraph on page 1, "Appendix A" on page 2).

## Ingest

```
dockit ingest examples/samples/report.pdf -o /tmp/dockit-examples/report
```

```json
{"ok":true,"cmd":"ingest","out":["/tmp/dockit-examples/report"],
 "stats":{"pages":2,"kind":"digital","tables":0,
          "est_tokens_full":60,"est_tokens_manifest":142},
 "next":"read /tmp/dockit-examples/report/manifest.json"}
```

`kind: "digital"` means every page already had a usable text layer, so no
OCR ran. This sample is small enough that its manifest (142 tokens) actually
costs more than its full text (60 tokens) — the ratio only pays off at real
document sizes. A 42-page report might run 41,200 tokens in full against
900 for its manifest, roughly a 45x reduction (see the manifest's
`totals` block on any larger docpack for the real numbers).

## Read the manifest, not `text.txt`

```
Read /tmp/dockit-examples/report/manifest.json
```

The manifest's `pages_index` gives, per page: `chars`, `est_tokens`,
`tables`, `images`, `heading`, `ocr_conf`. For this sample:

```json
"pages_index": [
  {"n": 1, "chars": 183, "est_tokens": 46, "tables": 0, "images": 0,
   "heading": "Quarterly Operations Review", "ocr_conf": null},
  {"n": 2, "chars": 56, "est_tokens": 14, "tables": 0, "images": 0,
   "heading": "Appendix A", "ocr_conf": null}
]
```

`ocr_conf: null` on a digital page (no OCR ran, so no confidence score).
Never open `docpack/text.txt` — it holds the entire document and exists only
so `dockit grep` has something to scan on disk; reading it defeats the
point of ingesting at all.

## Structure, cheaply: `outline`

```
dockit outline /tmp/dockit-examples/report
```

```json
{"ok":true,"cmd":"outline","stats":{"entries":2},
 "content":[{"page":1,"level":1,"text":"Quarterly Operations Review"},
            {"page":2,"level":1,"text":"Appendix A"}]}
```

Costs a handful of tokens — one line per heading — instead of the whole
document.

## Find something: `grep`

`grep` is **case-insensitive by default** (`--ignore-case` defaults on):

```
dockit grep /tmp/dockit-examples/report "appendix" --context 1
```

```json
{"ok":true,"cmd":"grep","stats":{"hits":1,"est_tokens":4,"truncated":false},
 "content":[{"page":2,"line":1,"snippet":"## Appendix A"}]}
```

Pass `--no-ignore-case` for an exact-case match — the same pattern then
finds nothing, because the document only has "Appendix", not "appendix":

```
dockit grep /tmp/dockit-examples/report "appendix" --no-ignore-case --context 1
```

```json
{"ok":true,"cmd":"grep","stats":{"hits":0,"est_tokens":0,"truncated":false}}
```

## Read exactly one page: `slice`

```
dockit slice /tmp/dockit-examples/report --pages 1
```

```json
{"ok":true,"cmd":"slice",
 "stats":{"pages":[1],"est_tokens":50,"truncated":false},
 "content":"<!-- page 1 -->\n## Quarterly Operations Review\n\nThis document summarises operational performance for the period under review, covering throughput, error\nrates and staffing across all regional units.\n"}
```

`outline`, `grep`, `slice`, and `table` are the only commands that return
document text, and every one is bounded by `--max-tokens` (default 1500,
global: `dockit --max-tokens N <cmd> ...`). If a result comes back
`"truncated": true`, narrow the query — don't just raise the budget.
