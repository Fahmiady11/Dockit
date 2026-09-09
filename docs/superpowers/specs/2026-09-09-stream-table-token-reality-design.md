# Design: flag stream tables that invented their own text

Status: approved, not implemented
Date: 2026-09-09
Branch: `dockit-implementation`

## 1. Purpose

`ingest` accepts a `stream`-strategy table on the reference document
(`ijazah1`, from `file_input/tes4.pdf`) that is not a table at all: a 20x6
grid laid over a page of prose, shredding words across cell boundaries —
`KEMENTERIAN` | `PENDIDIKA` | `N, KEBUDAYAAN,`. Every consumer that trusts the
manifest inherits it. The PHP code generator drew it over the document's own
text until phase 2 added a defence, and `dockit table` will hand an agent the
shredded rows as if they were data.

This adds one signal at the point of detection — **what fraction of a stream
table's tokens are real words on the page** — and flags the table when that
fraction is low. The table is still written. Nothing is deleted.

To be precise about what this signal detects: it is word-boundary violation,
not tabularity. It answers whether the grid's cell edges landed inside a
word, nothing more. A grid laid over ordinary prose whose column gutters
happen to fall on whitespace is the identical defect — a table that is not a
table — but it produces no fragments and so scores 1.000 and passes
unflagged. `ijazah1` is only caught because its cuts happened to land
mid-word; the same document re-paginated so its gutters missed every word
would dodge this signal while remaining just as invented. This is a real,
useful signal with that stated limit — not a general table detector.

## 2. Context: what is actually wrong, and what is not

Three facts, each verified against the source, that between them explain the
defect and bound the fix.

**Stream tables never have their text removed, by design.**
`src/dockit/ingest/__init__.py:110-121` restricts word exclusion to
`lattice` detections and says why:

> "Excluding words on a detection that unreliable would silently delete real
> prose instead of just a real table's duplicate; a lattice hit, from actual
> ruled lines on the page, is not making that same kind of mistake."

So a stream table's content is duplicated into the page's prose blocks on
purpose, and the code already calls that "a known gap" and warns about it.
This design does not touch that decision. Duplication is not the defect being
fixed here.

**The defect is that ingest cannot tell a good stream table from a fabricated
one.** Both are recorded identically — `strategy: "stream"`,
`confidence: 0.6` — so no consumer can distinguish them either.

**The discriminating signal is token reality.** A legitimate stream table's
cells contain words that exist on the page. A fabricated one contains
fragments that exist nowhere, because the grid cut through words. Measured
with `pdfplumber`'s own `page.extract_words()` at detection time:

| document | strategy | token reality | what the fragments are |
| --- | --- | --- | --- |
| `borderless_table` fixture | stream | **1.000** | none |
| `airy_borderless_table` fixture | stream | **1.000** | none |
| `tight_ledger` fixture | stream | **0.691** | `valu`+`e`, and `c`+`ol` 50 times |
| `ijazah1` (`file_input/tes4.pdf`) | stream | **0.576** | `PENDIDIKA`, `N,`, `EMBIL`, … |

`tight_ledger` is the case that settles the threshold. It sits between the
clean fixtures and the reference document, and inspection shows it is
genuinely damaged too — 108 of its tokens are fragments. It deserves the flag.
There is no legitimate table in the corpus scoring below 1.000.

**Lattice tables are out of scope for the metric.** Their text IS removed
from the page, so the same measurement returns 0.000–0.091 for perfectly good
tables. Applying it there would invert its meaning. The metric is computed
for `stream` detections only.

## 3. Selected architecture

### 3.1 The metric

For each accepted `stream` table, at the point of detection in
`ingest/tables.py`:

```
reality = |tokens(table cells) ∩ tokens(page words)| / |tokens(table cells)|
```

counted with multiplicity, over a normalisation that lowercases and strips
surrounding punctuation. Below `TOKEN_REALITY_MIN`, the table is flagged.

`page.extract_words()` is the right source rather than the page's lines or
blocks, for a plain reason: at the time tables are detected, blocks and lines
do not exist yet — `ingest/__init__.py` runs `tables.extract_tables` first,
precisely so block-building can exclude table-owned words afterwards. Page
words are the only text available at that moment, and they are also the most
direct expression of the question being asked: did this grid invent tokens
that are not words on the page?

This is a word-boundary check, not a tabularity check, and the difference
matters for what a passing score means. A high reality score says the cells
did not cut through any words; it says nothing about whether the region is
actually columnar data rather than prose whose gutters landed on spaces by
coincidence. The metric cannot see that case at all — it has no fragments to
count — so it will pass a grid over prose exactly as readily as it passes a
genuine table, provided the grid's edges happened to miss every word.

### 3.2 The threshold

`TOKEN_REALITY_MIN = 0.90`.

Justified by the measured spread, not by taste: every legitimate table in the
corpus scores exactly 1.000, and the worst-scoring damaged one scores 0.691.
Any value in `(0.691, 1.000)` separates them. 0.90 is chosen at the
conservative end of that band — it tolerates up to one token in ten being
unmatched, which absorbs a legitimate hyphenation or a stray glyph without
flagging, while still catching a table that has begun to fragment. A tighter
1.000 would flag on a single unlucky token; a looser 0.70 would pass
`tight_ledger`, whose 108 fragment tokens are exactly the damage this exists
to report.

### 3.3 Where the code lives, and why it is not shared

`convert/layout_ir.py` already contains `accept_stream_table`,
`normalize_tokens` and `STREAM_TOKEN_COVERAGE = 0.90`. This design
deliberately does NOT reuse them. Three reasons, in order of weight:

1. **The dependency runs one way.** `ingest` imports nothing from `convert`
   today, and it should not start: `convert` is downstream of `ingest`, and
   inverting that would make the ingest layer depend on a converter's
   internals.
2. **It is a different question with the opposite sign.**
   `accept_stream_table` is handed the candidate table's OWN lines and asks
   whether the cells account for the text in the region it claims — there,
   low coverage means the table failed to explain its region. Here the input
   is the whole page's words and low reality means the table invented tokens.
   The two thresholds happen to share a number; they do not share a meaning.
3. **`convert/layout_ir.py` and `tests/test_layout_ir.py` carry uncommitted
   changes from concurrent work.** Extracting a shared helper out of them
   would place a conflict in someone else's working tree for no architectural
   gain.

So `ingest/tables.py` gets its own small normaliser and its own constant, with
a docstring that names `accept_stream_table`, states that the duplication is
deliberate, and explains the sign difference — so the next reader does not
"fix" it by merging them.

### 3.4 The flag

`entry["suspect"] = "low_token_reality"`, plus a warning naming the page, the
table and the measured value.

This reuses a mechanism that already exists end to end. `suspect` is set today
for `duplicate_header` (`ingest/tables.py:768`) and is already carried by:

| consumer | behaviour |
| --- | --- |
| `ingest/__init__.py:253` | copies it onto the manifest entry |
| `cli.py:133,144` | `dockit table` warns "suspect (…) — read the page to confirm" |
| `convert/json.py:38` | passes it through to JSON output |
| `skills/doc-ingest`, `doc-extract`, `doc-convert` | documented |

Nothing in that path needs changing; a second reason slots into it.

### 3.5 The one consumer change

`codegen` extends the rule it already has. Today it skips a table whose text
is still in the page's text stream, detected by the absence of a
`role == "table"` stub block. That becomes: skip when there is no stub **or**
when the entry is `suspect`. Both absolute and template modes, one predicate.

`docx` is not changed — it already rejects this table through its own
independent coverage test. `html` and `json` are not changed. That scope was
chosen deliberately: `convert/html.py` and `convert/layout_ir.py` are both
dirty from concurrent work.

## 4. What changes in existing output

Honest accounting:

- `ijazah1`: its table gains `suspect: "low_token_reality"` and a warning.
  Codegen already skipped it via the no-stub rule, so generated PHP is
  unchanged; the receipt gains a line.
- `tight_ledger` fixture: gains the flag and a warning. I checked what depends
  on it before assuming this would be disruptive, and nothing does — it is
  referenced only by `conftest.py:95`, its own builder in `fixtures.py`, a
  round-trip check in `test_fixtures.py:44`, and a docstring mention in
  `test_ingest_digital.py:283`. **No existing test asserts a warning count or
  a `suspect` value for it**, so no expectation moves.
- `borderless_table`, `airy_borderless_table`: unchanged, and a test must pin
  that they stay unflagged.
- Every lattice table everywhere: unchanged, and untested by this metric.

So the only expectation changes are the new tests this work adds. That is a
smaller blast radius than a change to ingest usually carries, and it is a
direct consequence of the flag being advisory rather than a rejection.

## 5. The Word non-regression gate

`docx`, `docx_exact` and `docx_layout` do not read `suspect`. So after
re-ingesting, their output must be **identical**, and that is the gate proving
this change is additive rather than a silent behaviour shift.

Measured by hashing zip MEMBER CONTENT, not archive bytes — a `.docx` is a zip
whose entry mtimes have two-second granularity, so archive bytes differ
between runs while content does not:

```python
def content_hash(path):
    z = zipfile.ZipFile(path)
    h = hashlib.sha256()
    for name in sorted(z.namelist()):
        h.update(name.encode()); h.update(z.read(name))
    return h.hexdigest()[:16]
```

Baselines must be **recaptured from freshly re-ingested docpacks** before the
work starts, because the docpacks themselves change (they gain the field). The
gate is that the docx content hashes are the same before and after the code
change, over the same freshly-ingested inputs. The nine values recorded in the
previous phase's spec are NOT reusable here: they were taken from docpacks
ingested by the old code.

`git diff --stat -- src/dockit/convert/` must print nothing.

## 6. Error handling

No new error codes; the ingest convention holds. A page whose
`extract_words()` returns nothing, or a table whose cells are all empty,
yields no measurable ratio — such a table is left unflagged, because absence
of evidence is not evidence of fabrication. `BAD_INPUT` and `NOT_FOUND` remain
the only exceptions raised anywhere in this work.

## 7. Testing strategy

TDD, under the strict-assertion policy this project now runs under: assert
equality rather than membership, assert exact counts, hand-derive every
numeric expectation, and state in each test's docstring the wrong
implementation it would catch — a claim that must be TRUE of the assertion.

The four fixtures above are the measured cases and become the core tests:
1.000 and 1.000 stay unflagged; 0.691 and the reference document's 0.576 get
flagged. Plus: a lattice table is never measured; an empty-cell table is not
flagged; the warning text and the `suspect` value are asserted exactly; the
flag reaches the manifest, `dockit table`'s receipt, and JSON output; and
codegen skips a suspect table in both absolute and template mode while still
emitting a non-suspect one.

At least one test drives the real pipeline end to end — ingest a fixture PDF,
read the docpack, assert the flag — rather than hand-building an entry.

## 8. Success criteria

1. `ijazah1` re-ingested carries `suspect: "low_token_reality"` on its table,
   with a warning naming the page, the table id and the measured ratio.
2. `tight_ledger` likewise.
3. `borderless_table` and `airy_borderless_table` carry no `suspect`.
4. No lattice table anywhere gains the flag.
5. `dockit table` on a flagged table warns "read the page to confirm";
   `convert --to json` carries `suspect`.
6. Codegen emits no grid for a suspect table in absolute or template mode, and
   still emits one for a genuine table.
7. The nine docx content hashes are unchanged across the code change, over
   freshly re-ingested docpacks.
8. `git diff --stat -- src/dockit/convert/` prints nothing.
9. Full suite green.

## 9. Files in scope

```
src/dockit/ingest/tables.py          (the metric, the constant, the flag)
src/dockit/codegen/common.py         (skip a suspect table)
tests/test_ingest_tables.py
tests/test_codegen_ops.py            (or test_codegen_template.py, per the plan)
tests/test_cli.py
skills/doc-ingest/SKILL.md
skills/doc-extract/references/tables.md
```

## 10. Non-goals

- **Retuning stream detection itself.** Making pdfplumber stop shredding words
  is a larger, less certain change that would move output for every consumer.
  This design reports the damage; it does not prevent it.
- **Changing the lattice-only word-exclusion rule** at
  `ingest/__init__.py:124`. That decision is sound and documented.
- **Deleting or rejecting any table.** The flag is advisory.
- **Touching anything under `src/dockit/convert/`.**
- **Sharing code with `accept_stream_table`** — see §3.3.
