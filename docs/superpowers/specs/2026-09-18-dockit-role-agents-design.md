# Design: designer / developer / QA subagents for dockit accuracy work

Status: approved, not implemented
Date: 2026-09-18
Branch: `dockit-implementation`

## 1. Purpose

Dockit's value is fidelity: a converted docx/html/pdf/codegen output must
match its source. The project already has the instrument for that
(`tests/fidelity/`, `bin/fidelity-report`, `test_fidelity_metrics.py`,
committed baselines) and a track record of narrow, careful fixes (see the
box-width/indent commit series on this branch). What it lacks is a
repeatable *process* for using that instrument on every change: someone to
name the risk before code is written, someone to implement against it, and
someone independent to re-run it rather than trust a "tests pass" claim.

This adds three Claude Code subagents — `dockit-designer`,
`dockit-developer`, `dockit-qa` — that structure that process. They are
invoked manually via the Task tool, one phase at a time; nothing here
chains them automatically.

## 2. Scope

Applies to the whole dockit pipeline (ingest, extract, convert, codegen),
not just the current docx-layout work — the roles and the harness they
lean on are pipeline-agnostic.

Out of scope: automatic orchestration between the three agents, a new
metric or harness (the existing one is sufficient), CI wiring.

## 3. Components

### `dockit-designer` (perancang)
- **Model:** opus — this is the heavy-reasoning step (risk analysis,
  cross-cutting fidelity concerns), matching the user's stated preference
  for opus on design/debugging work.
- **Tools:** Read, Grep, Glob, Bash — read-only. No Edit/Write: this agent
  produces a plan, not code.
- **Job:** before implementation starts, read the relevant fidelity
  harness output and baseline for the area touched, identify the
  fidelity-risk dimensions in play (indent/margin math, table/column
  geometry, page-break placement, font metrics, image scaling, etc.),
  and write a short design note: what changes, which existing
  tests/baselines are affected, what new test cases or fixtures are
  needed. Follows the existing `docs/superpowers/specs/` convention when
  the change is big enough to warrant a file; otherwise reports inline.

### `dockit-developer`
- **Model:** opus — fidelity fixes in this codebase are typically
  cross-file geometry/layout work (see recent commit history), which the
  user's stated preference also puts in the opus tier, not the
  mechanical-edit tier.
- **Tools:** Read, Edit, Write, Grep, Glob, Bash.
- **Job:** implement the designer's plan using this project's existing
  TDD workflow. Before reporting done, must run the relevant pytest
  modules and `bin/fidelity-report` for the affected document(s) and
  show the output — not merely claim tests pass.

### `dockit-qa`
- **Model:** sonnet — independent verification and running checks is
  explicitly the "simple work" tier in the user's stated preference.
- **Tools:** Read, Grep, Glob, Bash. No Edit/Write — QA reports, it does
  not fix.
- **Job:** re-run the full relevant suite and `bin/fidelity-report`
  independently of whatever the developer reported, compare generated
  output against source/baseline, compute the fidelity metrics the
  harness already defines, and flag regressions. Output is one line per
  finding, severity-tagged, no unrelated formatting nits, no praise.

## 4. Data flow

```
perancang (opus, read-only)
   -> design note (fidelity risk + test plan)
developer (opus, read/write)
   -> implementation + local pytest/fidelity-report run
QA (sonnet, read-only)
   -> independent re-run + fidelity metrics + findings
```

Each arrow is a manual handoff — the user (or main thread) invokes the
next agent with the previous agent's output as context. No agent invokes
another.

## 5. Testing

These are prompt/config definitions, not application code — "testing"
means a dry run of each agent against a real (small) fidelity task after
creation, to confirm the frontmatter loads correctly (`tools:`, `model:`
respected) and each agent stays within its read-only/read-write boundary.

## 6. Files

- `.claude/agents/dockit-designer.md`
- `.claude/agents/dockit-developer.md`
- `.claude/agents/dockit-qa.md`
