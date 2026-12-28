---
name: test-driven-development
description: Use when implementing any feature or bugfix, before writing implementation code
---

# Test-Driven Development (TDD)

## Overview

Write the test first. Watch it fail. Write minimal code to pass.

**Core principle:** If you didn't watch the test fail, you don't know if it tests the right thing.

**Violating the letter of the rules is violating the spirit of the rules.**

## When to Use

**Always:**
- New features
- Bug fixes
- Refactoring
- Behavior changes

**Exceptions (ask your human partner):**
- Throwaway prototypes
- Generated code
- Configuration files

Thinking "skip TDD just this once"? Stop. That's rationalization.

## The Iron Law

```text
NO PRODUCTION CODE WITHOUT A FAILING TEST FIRST
```

Write code before the test? Delete it. Start over.

**No exceptions:**
- Don't keep it as "reference"
- Don't "adapt" it while writing tests
- Don't look at it
- Delete means delete

Implement fresh from tests. Period.

## Red-Green-Refactor

```dot
digraph tdd_cycle {
    rankdir=LR;
    red [label="RED\nWrite failing test", shape=box, style=filled, fillcolor="#ffcccc"];
    verify_red [label="Verify fails\ncorrectly", shape=diamond];
    green [label="GREEN\nMinimal code", shape=box, style=filled, fillcolor="#ccffcc"];
    verify_green [label="Verify passes\nAll green", shape=diamond];
    refactor [label="REFACTOR\nClean up", shape=box, style=filled, fillcolor="#ccccff"];
    next [label="Next", shape=ellipse];

    red -> verify_red;
    verify_red -> green [label="yes"];
    verify_red -> red [label="wrong\nfailure"];
    green -> verify_green;
    verify_green -> refactor [label="yes"];
    verify_green -> green [label="no"];
    refactor -> verify_green [label="stay\ngreen"];
    verify_green -> next;
    next -> red;
}
```

### RED - Write Failing Test

Write one minimal test showing what should happen.

<Good>
```typescript
test('retries failed operations 3 times', async () => {
  let attempts = 0;
  const operation = () => {
    attempts++;
    if (attempts < 3) throw new Error('fail');
    return 'success';
  };

  const result = await retryOperation(operation);

  expect(result).toBe('success');
  expect(attempts).toBe(3);
});
```
Clear name, tests real behavior, one thing
</Good>

<Bad>
```typescript
test('retry works', async () => {
  const mock = jest.fn()
    .mockRejectedValueOnce(new Error())
    .mockRejectedValueOnce(new Error())
    .mockResolvedValueOnce('success');
  await retryOperation(mock);
  expect(mock).toHaveBeenCalledTimes(3);
});
```
Vague name, tests mock not code
</Bad>

**Requirements:**
- One behavior
- Clear name
- Real code (no mocks unless unavoidable)

### Verify RED - Watch It Fail

**MANDATORY. Never skip.**

```bash
npm test path/to/test.test.ts
```

Confirm:
- Test fails (not errors)
- Failure message is expected
- Fails because feature missing (not typos)

**Test passes?** You're testing existing behavior. Fix test.

**Test errors?** Fix error, re-run until it fails correctly.

**Edited the test after watching RED?** Re-run RED against the unpatched code — an edited test that was never re-observed failing can silently pass for the wrong reason.

### GREEN - Minimal Code

Write simplest code to pass the test.

<Good>
```typescript
async function retryOperation<T>(fn: () => Promise<T>): Promise<T> {
  for (let i = 0; i < 3; i++) {
    try {
      return await fn();
    } catch (e) {
      if (i === 2) throw e;
    }
  }
  throw new Error('unreachable');
}
```
Just enough to pass
</Good>

<Bad>
```typescript
async function retryOperation<T>(
  fn: () => Promise<T>,
  options?: {
    maxRetries?: number;
    backoff?: 'linear' | 'exponential';
    onRetry?: (attempt: number) => void;
  }
): Promise<T> {
  // YAGNI
}
```
Over-engineered
</Bad>

Don't add features, refactor other code, or "improve" beyond the test.

### Verify GREEN - Watch It Pass

**MANDATORY.**

```bash
npm test path/to/test.test.ts
```

Confirm:
- Test passes
- Other tests still pass, including every test file that reads the changed source
- Output pristine (no errors, warnings)

**Test fails?** Fix code, not test.

**Other tests fail?** Fix now.

### REFACTOR - Clean Up

After green only:
- Remove duplication
- Improve names
- Extract helpers

Keep tests green. Don't add behavior.

### Repeat

Next failing test for next feature.

## Good Tests

| Quality | Good | Bad |
|---------|------|-----|
| **Minimal** | One thing. "and" in name? Split it. | `test('validates email and domain and whitespace')` |
| **Clear** | Name describes behavior | `test('test1')` |
| **Shows intent** | Demonstrates desired API | Obscures what code should do |

When writing or changing any test, read [writing-good-tests.md](writing-good-tests.md) for the rules that keep tests honest:
- Name the production change that would make the test fail — before writing it
- Assert on real behavior, never on mock behavior
- Keep test-only code in test utilities, out of production classes
- Understand a dependency's side effects before mocking it

## Test Efficiency & Anti-Test-Bloat Rules

### 1. Anti-Test-Bloat Rules
- **Mandatory Parametrization:** Never write multiple copy-pasted `def test_*` functions that test the same logic branch with different inputs. Always consolidate variations into a single `@pytest.mark.parametrize` (or table-driven) test.
- **No Trivial Boilerplate Tests:** Do NOT write tests that merely assert Python language features, Pydantic default field values, or trivial getters/setters without business logic. Every test must verify a distinct behavioral contract or edge case from the Spec/HLD.
- **Fixture Scope & Timing Discipline:** Any read-only fixture (loading JSON snapshots, parsing ASTs, spinning up mock servers or headless browsers) MUST use `scope="module"` or `scope="session"` — never `scope="function"`. Warm up JIT, lazy-import, or first-compile paths before timing assertions, especially under coverage instrumentation.

### 2. Tiered Test Execution Protocol
- **Tier 1 — Task Implementation & Intermediate Fix Rounds:**
  Run ONLY static checks (`ruff`, `mypy`, `lint-imports`) + explicitly scoped test files with bounded workers (`d3nexus safe-run --profile pytest -- uv run pytest <changed_test_files> -n 4 --timeout=30 -q --tb=short`, or `run_safe_node_test.py` for Node). **NEVER** pass `-n auto` / `--test-concurrency=0` or run `tests/e2e` / unfiltered repo-wide `pytest` during intermediate steps. The safe runner stops a pytest run after 300 s (600 s with `--cov`); split a longer run by file or set `--wall-timeout-secs`.
- **Tier 2 — Pre-Review / Pre-Gate Fast Regression:**
  Run unit + integration tests with bounded host-governed concurrency (`<= 4` workers), excluding `tests/e2e`:
  `d3nexus safe-run --profile pytest -- uv run pytest --ignore=tests/e2e -m "not slow and not acceptance and not live_llm" -n 4 --dist loadscope --timeout=30 -q --tb=short`
- **Tier 3 — Final Gate Convergence Only (Run Exactly Once per Epic):**
  Run Tier 2 + the session-scoped `tests/e2e` Playwright suite (`--workers=2`) + `audit_epic.py` / `quality_check`.

### 3. Memory & Process-Group Safety (RED-Phase Heap & Orphan Guard)
- **Non-Enumerable Cyclic Mock Graph Edges (JavaScript / TypeScript):** Custom DOM or object-graph mocks with bidirectional parent/child references (`parentNode`/`parentElement` + `children`/`childNodes`) or self-referential globals (`globalThis.window = globalThis`) MUST mark cyclic back-edges `enumerable: false` via `Object.defineProperty`. During RED-phase failures, Node's `AssertionError` constructor runs `util.inspect(..., { customInspect: false, depth: Infinity })`, ignoring `[Symbol.for('nodejs.util.inspect.custom')]` and exhausting multi-gigabyte V8 heaps if cyclic edges are enumerable.
- **Process-Group (`PGID`) Sandbox & No Unbounded Defaults:** Never run test commands with `--test-concurrency=0`, `pytest -n auto`, `--workers > 4`, `--concurrency > 4`, `-parallel-testing-worker-count > 2`, `--max-workers > 4`, or `--timeout=0`. Execute multi-process runners via `d3nexus safe-run` (`scripts/safe_command_runner.py`) so host memory pressure fast-fails (`Exit 75`) and every child `PGID` is reaped via `os.killpg(pgid, signal.SIGKILL)` on timeout or cancellation.

## Common Rationalizations

| Excuse | Reality |
|--------|---------|
| "Too simple to test" | Simple code breaks. Test takes 30 seconds. |
| "I'll test after" | Tests written after pass immediately — which proves nothing. They may test the wrong thing, test the implementation instead of the behavior, or miss the edge case you forgot. You never watched it fail, so you never proved it can catch the bug. Test-first forces that failure. |
| "Tests after achieve same goals (spirit not ritual)" | Tests-after answer "what does this do?"; tests-first answer "what should this do?" Tests written after are biased by the code you already wrote — you verify the cases you remembered, not the ones you'd have discovered. Coverage without proof the tests work. |
| "Already manually tested" | Manual testing is ad-hoc: no record of what you covered, no way to re-run it when the code changes, easy to forget cases under pressure. "Worked when I tried it" ≠ comprehensive. Automated tests run the same way every time. |
| "Deleting X hours is wasteful" | Sunk cost fallacy — that time is already spent either way. The real choice: rewrite with TDD (high confidence) vs. keep it and bolt tests on after (low confidence, likely bugs). Keeping code you can't trust is the waste. |
| "Keep as reference, write tests first" | You'll adapt it. That's testing after. Delete means delete. |
| "Need to explore first" | Fine. Throw away exploration, start with TDD. |
| "Test hard = design unclear" | Listen to test. Hard to test = hard to use. |
| "TDD will slow me down" | TDD IS the pragmatic path: catches bugs before commit, prevents regressions, lets you refactor without fear. "Pragmatic" shortcuts mean debugging in production — slower, not faster. |
| "Manual test faster" | Manual doesn't prove edge cases. You'll re-test every change. |
| "Existing code has no tests" | You're improving it. Add tests for existing code. |
| "A Node.js test is sufficient to prove this web UI feature works." | Node tests prove only pure data logic. 80% of web defects occur in DOM queries, event bubbling, and CSS rendering. Tier C requires headless Playwright execution with Zero-Console-And-Layout-Defect Watchdog. |
| "This component is simple; hardcoding mock data in a stub is enough." | Method-level stubs bypass JSON deserialization and network interceptors. Wire-level fixtures from `shared-contracts/` are mandatory. |
| "The red errors in the browser console are just harmless warnings." | The Zero-Console-Error rule fails Gate 4 on any browser console error or uncaught exception. |
| "I cannot launch a mobile simulator, so I will write a unit test instead." | Mobile Tier C requires Subcutaneous Testing with real DI and in-memory persistence. Pure unit tests cannot be tagged as Tier C. |
| "I ported the HTML structure and JS logic from the Visual Companion mockup, and the DOM selectors match in Playwright." | Porting HTML/JS without verifying computed CSS styles results in broken, unstyled layouts. Tier C2 tests for UI components MUST assert `getComputedStyle` and `getBoundingClientRect` properties (non-zero dimensions, layout display mode, `scrollHeight <= clientHeight + 1` overflow clipping, overlay occlusion hit-tests across viewports, `mouse.wheel` scrollability, and mutually exclusive state visibility, while respecting standard clipped `.sr-only` accessibility patterns) against the Visual Companion design. |

### Doubt-Driven Verification Protocol

When verifying claims or reviewing implementation evidence:
1. **CLAIM**: Identify the assertion made by the code, test, or author (e.g. "feature X is tested end-to-end").
2. **EXTRACT**: Inspect concrete evidence files (JUnit XML classnames, Playwright traces, network mocks).
3. **DOUBT**: Scrutinize whether mocks bypass the real bug or fake integration runner provenance (e.g. stand-in widgets replacing platform views, route handlers tested without assembled server middleware, or LLM prompt examples leaking from the eval/holdout set).
4. **RECONCILE**: Verify against real production code paths, failing immediately on pure unit test fakery.

## Red Flags - STOP and Start Over

- Code before test
- Test after implementation
- Test passes immediately
- Can't explain why test failed
- Tests added "later"
- Rationalizing "just this once"
- "I already manually tested it"
- "Tests after achieve the same purpose"
- "It's about spirit not ritual"
- "Keep as reference" or "adapt existing code"
- "Already spent X hours, deleting is wasteful"
- "TDD is dogmatic, I'm being pragmatic"
- "This is different because..."

**All of these mean: Delete code. Start over with TDD.**

## Example: Bug Fix

**Bug:** Empty email accepted

**RED**
```typescript
test('rejects empty email', async () => {
  const result = await submitForm({ email: '' });
  expect(result.error).toBe('Email required');
});
```

**Verify RED**
```bash
$ npm test
FAIL: expected 'Email required', got undefined
```

**GREEN**
```typescript
function submitForm(data: FormData) {
  if (!data.email?.trim()) {
    return { error: 'Email required' };
  }
  // ...
}
```

**Verify GREEN**
```bash
$ npm test
PASS
```

**REFACTOR**
Extract validation for multiple fields if needed.

## Verification Checklist

Before marking work complete:

- [ ] Every new function/method has a test
- [ ] Watched each test fail before implementing
- [ ] Each test failed for expected reason (feature missing, not typo)
- [ ] Wrote minimal code to pass each test
- [ ] All tests pass
- [ ] Output pristine (no errors, warnings)
- [ ] Tests use real code (mocks only if unavoidable)
- [ ] Edge cases and errors covered
- [ ] Input variations consolidated with `@pytest.mark.parametrize` / table tests (zero copy-pasted boilerplate or trivial Pydantic-default/getter tests)
- [ ] Read-only, AST/snapshot, server, and browser fixtures use `scope="module"` or `scope="session"` (and intermediate checks stayed in Tier 1)

Can't check all boxes? You skipped TDD. Start over.

A `testWidgets` test that hangs, or a fake server that accepts every value: read [Flutter Widget Cleanup Hangs](../dev-implementation/references/ui-and-test-lessons.md#flutter-widget-cleanup-hangs) and [Fake Server Wire-Value Rejection](../dev-implementation/references/ui-and-test-lessons.md#fake-server-wire-value-rejection).

## When Stuck

| Problem | Solution |
|---------|----------|
| Don't know how to test | Write wished-for API. Write assertion first. Ask your human partner. |
| Test too complicated | Design too complicated. Simplify interface. |
| Must mock everything | Code too coupled. Use dependency injection. |
| Test setup huge | Extract helpers. Still complex? Simplify design. |

## Debugging Integration

Bug found? Write failing test reproducing it. Follow TDD cycle. Test proves fix and prevents regression.

Never fix bugs without a test.

## Final Rule

```text
Production code → test exists and failed first
Otherwise → not TDD
```

No exceptions without your human partner's permission.
