---
name: verification-before-completion
description: Use when about to claim work is complete, fixed, or passing, before committing or creating PRs - requires running verification commands and confirming output before making any success claims; evidence before assertions always
---

# Verification Before Completion

## Overview

**Core principle:** Evidence before claims, always.

**Violating the letter of this rule is violating the spirit of this rule.**

## The Iron Law

```text
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE
```

If you haven't run the verification command in this message, you cannot claim it passes.

## The Gate Function

```text
BEFORE claiming any status or expressing satisfaction:

1. IDENTIFY: What command proves this claim?
2. RUN: Execute the FULL command (fresh, complete)
3. READ: Full output, check exit code, count failures
4. VERIFY: Does output confirm the claim?
   - If NO: State actual status with evidence
   - If YES: State claim WITH evidence
5. ONLY THEN: Make the claim

Skip any step = lying, not verifying
```

## Common Failures

| Claim | Requires | Not Sufficient |
|-------|----------|----------------|
| Tests pass | The run's own summary line (`N passed`) with 0 failures, on an immutable or clean tree; inspect full log file (not `\| tail`); assertion-level baseline parity | Previous run, "should pass", matching total count only, or exit 0 of a pipeline, which is the status of its last command |
| New browser E2E stable | Repeated run (`--repeat-each 3`) passing on real assembled server/middleware | Single green run or isolated route handler |
| Linter clean | Linter output: 0 errors | Partial check, extrapolation |
| Build succeeds | Build command: exit 0 | Linter passing, logs look good |
| Bug fixed | Test original symptom (and real model/canary output for ML/LLM): passes; when the fix aims at some of many cases, three counts: cases with the problem, cases changed, cases changed without the problem | Code changed, assumed fixed, synthetic toy score, the target count alone |
| Regression test works | Red-green cycle verified (re-run RED after any test edit) | Test passes once |
| Absence / "none found" | Exhaustive grep/find/query command output showing 0 matches | Memory, sampling one directory, "looks clean" |
| Diagnostic metrics / counts | Recomputed totals and verified file/data provenance from the current run; label active runs `unconfirmed (in-flight)`; the same holds for every number in an approval question, with the names behind it | Stale artifacts, unverified arithmetic, in-flight totals |
| Effect on users (outage, loss, delay) | The path that reaches the code: screen or trigger, callers, switches, and the client guidance of the contract entry; otherwise write "found in the code, reach not checked" | The defective line alone |
| Service restarted & healthy | Preserved required env vars/flags + fresh health/canary probe | Bare restart dropping env vars |
| Commit message claims | Every bullet cross-checked against `git diff --cached --stat` / `git diff --cached` | Writing bullets from memory of earlier edits |
| Agent completed | VCS diff shows changes | Agent reports "success" |
| Requirements met | Line-by-line checklist; for each approved rule its exact wording and the name of the test that fails when it is broken | Tests passing, or a test of a narrower or wider rule |

**Concurrent heavy runs:** the check for concurrent heavy processes (`cargo`, `rustc`, Playwright) must gate the command, as a separate read-first call or an `if` guard that exits before launch, never `;`-chained beside it (the command then runs whatever the check found). For the quiet wait, poll `pgrep -f '[c]argo |[r]ustc|[p]laywright'` every 20 s until it prints nothing, then launch.

**Existing screens:** before claiming verification on a change to an existing screen or dialog, load [Restyling Existing Dialogs and Real-Font Widths](../dev-implementation/references/ui-and-test-lessons.md#restyling-existing-dialogs-and-real-font-widths).

## Red Flags - STOP

- Using "should", "probably", "seems to"
- Expressing satisfaction before verification ("Great!", "Perfect!", "Done!", etc.)
- About to commit/push/PR without verification
- Trusting agent success reports
- Relying on partial verification
- Thinking "just this once"
- Tired and wanting work over
- **ANY wording implying success without having run verification**

## Rationalization Prevention

| Excuse | Reality |
|--------|---------|
| "Should work now" | RUN the verification |
| "I'm confident" | Confidence ≠ evidence |
| "Just this once" | No exceptions |
| "Linter passed" | Linter ≠ compiler |
| "Agent said success" | Verify independently |
| "I'm tired" | Exhaustion ≠ excuse |
| "Partial check is enough" | Partial proves nothing |
| "Different words so rule doesn't apply" | Spirit over letter |

## Key Patterns

**Tests:**
```text
✅ [Run test command] [See: 34/34 pass] "All tests pass"
❌ "Should pass now" / "Looks correct"
```

**Regression tests (TDD Red-Green):**
```text
✅ Write → Run (pass) → Revert fix → Run (MUST FAIL) → Restore → Run (pass)
❌ "I've written a regression test" (without red-green verification)
```

**Build:**
```text
✅ [Run build] [See: exit 0] "Build passes"
❌ "Linter passed" (linter doesn't check compilation)
```

**Requirements:**
```text
✅ Re-read plan → Create checklist → Verify each → Report gaps or completion
❌ "Tests pass, phase complete"
```

**Agent delegation:**
```text
✅ Agent reports success → Check VCS diff → Verify changes → Report actual state
❌ Trust agent report
```

**Claims of absence, provenance & commit bullets:**
```text
✅ Run exhaustive grep/query → Verify file timestamps/provenance → Cross-check `git diff --cached`
❌ "No other callers exist" from memory / citing stale run metrics / claiming edits not in staged diff
```

## When To Apply

**ALWAYS before:**
- ANY variation of success/completion claims
- ANY expression of satisfaction
- ANY positive statement about work state
- Committing, PR creation, task completion
- Moving to next task
- Delegating to agents

**Rule applies to:**
- Exact phrases
- Paraphrases and synonyms
- Implications of success
- ANY communication suggesting completion/correctness
