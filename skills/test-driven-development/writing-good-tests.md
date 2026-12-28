# Writing Good Tests

**Load this reference when:** writing or changing tests, adding mocks, or
adding cleanup/helper methods for tests.

## Overview

A test exists to catch a specific break. Two principles govern everything
here:

```text
1. Every test names the break it catches
2. Every test exercises the real thing
```

Strict TDD produces both naturally: a test written first and watched
failing against real code has already proven it can fail, and only earns
a mock when the real dependency proves slow or external.

## Principle 1: Name the Break

Before writing the test body, answer: **what production change should
make this test fail — and is that change a bug or a decision?** A test
earns its place by catching a wrong branch, missing side effect, wrong
argument, boundary case, or broken contract.

**Derive expectations independently.** Use literals and hand-checked
fixtures; table-driven tests with literal `want` values are the preferred
shape. An expectation computed by the code under test — or its helpers —
passes no matter what that code does:

```typescript
// ❌ Mirror assertion: the same builder computes both sides — always true
const expected = buildSearchQuery({ tag: 'urgent' });
expect(buildSearchQuery({ tag: 'urgent' })).toBe(expected);

// ✅ Hand-derived literal
expect(buildSearchQuery({ tag: 'urgent' })).toBe('tag:"urgent"');
```

**No change detectors.** If only intentional decisions can fail a test —
a constant's value, exact message wording, private structure — it fires
on redesign and sleeps through bugs. Test the behavior that depends on
the decision: not `expect(MAX_RETRIES).toBe(5)` but "a failing call is
retried 5 times and the 6th attempt never happens."

**Behavior, not text.** Asserting that a script, skill, or config
contains an exact line proves only that the source is the source. Run
scripts against controlled inputs and assert outputs, side effects, or
exit codes. Documents that instruct agents are tested by the consuming
agent's behavior (d3nexus:writing-skills); prose for humans earns no
test at all.

**Your code, not the framework.** Test the contract your code makes at
its boundaries — the route you register, the query you emit, the payload
you produce. Upstream mechanics are their maintainers' tests to write
(the classic: asserting your router invokes a registered handler — that
is the framework's test, not yours). When upstream behavior genuinely
surprised you, write one narrow characterization test naming the
assumption. The same boundary applies inside your code: constructors,
getters, constants, and trivial forwarding earn tests only when they
validate, normalize, default, derive, enforce, or cause side effects —
otherwise assert the first consumer-visible result that depends on them.

### Gate Function

```text
BEFORE writing the test body:
  Name the production change that would make this test fail.

  Cannot name one            → redesign around an observable behavior
  "The source text changed"  → run the artifact and assert its effects
  Only intentional decisions → change detector; test the behavior
                               that depends on the decision

  Confirm the expected value is derived without the code under test.
  IF it reuses the code's logic or helpers:
    Replace it with a literal or hand-checked fixture
```

## Principle 2: Exercise the Real Thing

**The mock earns no assertions.** A mock assertion passes when the mock
is present and fails when it is absent — it says nothing about the
component. Assert the real component's behavior; if the mock is what you
are checking, unmock it or delete the assertion.

```typescript
// ✅ Real behavior
expect(screen.getByRole('navigation')).toBeInTheDocument();

// ❌ Mock existence
expect(screen.getByTestId('sidebar-mock')).toBeInTheDocument();
```

**your human partner's correction:** "Are we testing the behavior of a
mock?"

**Mock at the right level.** Learn every side effect of the real method
before replacing it; mock the slow or external operation and keep what
the test depends on real. When unsure, run the test against the real
implementation first and observe what actually needs to happen.

```typescript
// ❌ The mock swallows the config write that duplicate detection reads
vi.mock('ToolCatalog', () => ({
  discoverAndCacheTools: vi.fn().mockResolvedValue(undefined)
}));

// ✅ Mock only the slow server startup; the config write stays real
vi.mock('MCPServerManager');
```

**Make doubles specific.** When arguments, call counts, or ordering are
part of the contract, assert them — a fake that accepts anything verifies
nothing. Give each branch (success, error, malformed) its own fixture or
spy, so the wrong branch cannot satisfy the expectation.

**Mirror real data completely.** Mock the complete structure as it exists
in reality — all documented fields — not just the ones your test reads.
Partial mocks fail silently when downstream code reads an omitted field:
the test passes while integration breaks.

**Seed what the writer leaves behind.** When a test puts a row into a
queue or a store itself, name the code that writes such a row in the
product and the first state that it gives the row. At least one test for
each acceptance criterion lets the real writer make the row.

**Production classes carry production methods only.** Cleanup that only
tests need lives in test utilities, never as a `destroy()` on the
production class. Ask: is this method called only from tests? Does this
class own this resource's lifecycle? Wrong answers → test utility.

**Prefer real components over complex mocks.** When mock setup outgrows
the test logic, mocks miss methods the real components have, or tests
break when the mock changes, switch to an integration test with real
components — especially for native platform views (stand-in widgets hide
gesture-arena conflicts), stateful SDK controllers, and assembled HTTP/RPC
servers (testing an isolated route handler skips auth, CORS, and body-size
middleware). When mocking an external CLI or API, calibrate fixtures against
at least 5 real sampled records and real exit codes. **your human partner's
question:** "Do we need to be using a mock here?"

**Show that the witness can see.** A check that something is absent from
a log, a list or a screen needs a positive control: start the logging
with the app's own start-up code, and assert that an ordinary line of
the same journey is present from each path that writes. A negative
assertion on an empty log proves nothing.

**Follow the advice.** When a refusal or an error message tells the user
what to do next, a test performs exactly those steps in every state that
can raise the message, and asserts that the system works afterwards.

### Gate Function

```text
BEFORE adding a mock or test helper:
  List the real method's side effects; keep the ones the test
  depends on real — mock the slow/external level below them.

  Mock responses mirror the complete real structure.

  A method only tests call lives in test utilities, not production.

  About to assert on the mock itself?
    Unmock it or delete the assertion.
```

## Browser & Async UI Tests

When writing Playwright or browser-driven UI tests, guard against false-green DOM passes:
- **Scroll & clipping geometry**: On `overflow: hidden` or flex/grid containers, assert `scrollHeight <= clientHeight + 1` (and `scrollWidth <= clientWidth + 1`) and exercise real `mouse.wheel` scrolling across both axes so clipped or pointer-trapped panes fail immediately.
- **Overlay occlusion & visual proof**: Hit-test interactive targets (`document.elementFromPoint` / real clicks) RED-first across desktop, tablet, and mobile viewports and capture screenshots so sticky headers, modals, or drawers cannot silently occlude controls.
- **Transient flicker under latency**: Probe `requestAnimationFrame` / DOM stability under 100–200 ms delayed route mocks during navigation or state transitions to catch single-frame flash regressions.
- **Async settling, unload transport & media**: Wait for async effects/network calls to settle before making negative assertions ("element not present"); test page-unload telemetry through `keepalive` / `navigator.sendBeacon` rather than assuming plain `fetch` completes; trigger explicit user-gesture media playback and assert existing player-instance reuse rather than silent recreation.
- **Repeatability**: Run newly authored browser E2E scenarios multiple times (`--repeat-each 3`) before treating them as flake-free.

## ML & LLM Pipeline Tests

- **Calibrate gates on real model outputs**: Derive confidence thresholds and rejection rules from real model output distributions rather than synthetic toy scores.
- **Keep prompt examples disjoint from eval/holdout sets**: Few-shot examples embedded in prompts must never overlap with evaluation or holdout fixtures.
- **Self-contained retries & live canaries**: Retry/repair prompts must carry explicit record IDs and schema context; validate end-to-end structured parsing and canary outputs rather than isolated string fragments.

## Tests Ship With the Implementation

The TDD cycle — failing test, minimal implementation, refactor — is what
"complete" means. Ship the tests the behavior needs and only those:
trivial code and human prose earn none, and a test written to satisfy
process costs maintenance forever.

## The Mutation Check

Before finishing, mentally mutate the production code; at least one test
should fail for each realistic mutation:

- Wrong constant or argument
- Wrong branch handler
- Missing state change or side effect
- Empty or default return
- Missing validation for zero, empty, nil, unauthorized, or malformed input

A mutation nothing catches marks the behavior as unprotected — or the
test as tautological.

Run real mutants only in two cases:

- **You amend an existing test.** Inject two faults that the old version
  caught in the old code and that are still faults after your change; the
  new version must catch both. A purely mechanical edit (renamed fixture,
  formatting; no assertion or logic changed) needs none.
- **The RED run was weak (it stopped at a load error or a missing symbol) and
  the risk is high.** The row has a `Needs` value, so Gate 4 reports it as
  `UNPROVABLE`; or the code is load-bearing (`review_tier: "full"`); or it
  wires a check to an exit code, and then the mutant goes on that line.

Put at most three mutants in one command and run it once. Copy the files
first, restore them from the copies and compare: `git diff` does not show a
change in a new, untracked file. The implementer runs the mutants, never the
reviewer. Never run a mutated migration or write path against a shared
database or a live service; if no other test reaches that code, run no
mutant and say so in your result note. Give a loop whose end depends on
the code under test an upper limit, and assert that the end was reached.
Run mutants under a time limit, so that one that never finishes fails
instead of hanging.

## Quick Reference

| When you... | Do |
|-------------|-----|
| Write any test | Name the break it catches — a bug, not a decision |
| Build an expected value | Derive it by hand; never with the code under test |
| Test a script or document | Run it / pressure-test its consumer; never grep its text |
| Reach for a dependency test | Test your boundary contract, not their documented mechanics |
| Want to assert on a mocked element | Test the real component, or unmock it |
| Are about to mock a method | Learn its side effects; mock the slow/external level |
| Build a mock response | Mirror the real structure completely |
| Need cleanup only tests use | Put it in test utilities |
| Watch mock setup balloon | Switch to an integration test with real components |
| Finish a test file | Run the mutation check |
| Vary inputs on the same branch | Consolidate into `@pytest.mark.parametrize` / table tests (never copy-paste `def test_*`) |
| Load read-only JSON, AST, server, or browser fixtures | Set `scope="module"` or `scope="session"`, never `scope="function"` |

## Warning Signs

- Setup and assertion share the same object, guaranteeing equality
- The test can fail only through a panic, crash, or missing selector
- The test fails on every intentional change, never on accidental breakage
- Expected values are hidden behind loops, builders, or helpers
- The test greps source text, or asserts a removed symbol stays removed
- The test would still matter if only the framework remained
- The test exists for coverage, checking no side effect or outcome
- An assertion checks a `*-mock` test ID, or fails if you remove the mock
- A method is called only from test files
- Mock setup is more than half the test, or you can't explain why the mock is needed
- Mocking "just to be safe"
