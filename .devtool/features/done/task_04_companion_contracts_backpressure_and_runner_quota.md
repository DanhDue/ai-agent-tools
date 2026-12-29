---
id: "task_04_companion_contracts_backpressure_and_runner_quota"
status: "done"
priority: "high"
assignee: null
epic: "obs_batch3_code_fixes"
dueDate: null
created: "2026-12-29T08:35:00+07:00"
modified: "2026-12-29T02:59:16Z"
completedAt: "2026-12-29T02:59:16Z"
labels: ["concurrency", "contracts", "lifecycle"]
order: "04"
review_tier: "full"
---

# Task 04: Visual Companion, Prereq Grounding, Back-Pressure and Quota Gate

## Epic Reference

- **HLD**: [obs_batch3_code_fixes.md](../../epic/obs_batch3_code_fixes/obs_batch3_code_fixes.md)
- **Source Spec**: [2026-12-28-obs-batch3-code-fixes-design.md](../../epic/obs_batch3_code_fixes/2026-12-28-obs-batch3-code-fixes-design.md)
- **BDD Suite**: [bdd_scenarios.md](../../epic/obs_batch3_code_fixes/bdd_scenarios.md)
- **Observations**: `#2607`, `#2609`, `#2553`, `#2622`, `#2544` (runner `strict=False` JSON parse), `#2626` (runner `auth_expired` stop propagation)

## Requirement Analysis

1. **`#2607` — Visual companion `window.brainstorm.choice(value)` reaches `events` file:**
   - Update `skills/dev-brainstorming/scripts/helper.js` `window.brainstorm.choice(value)` to send `{ type: 'choice', choice: value, value }`.
   - Update `skills/dev-brainstorming/scripts/server.cjs:234` to persist events when `event.choice !== undefined || (event.type === 'choice' && event.value !== undefined)` (normalizing `choice: event.choice ?? event.value`).
2. **`#2609` — Ground `(new)` paths against prerequisite-epic files:**
   - Update `skills/dev-implementation/resources/scripts/check_task_contract.py:595` to pass `(prereq_files or set()) | (ancestor_new_files or set())` to `_grounded_new_claims`.
3. **`#2553` — `scripts/back_pressure.py` counts active merge/landed Gate 5 rows as landed & explains unlanded entries:**
   - Update `scripts/back_pressure.py` (`has_landed` and `awaiting_epics`) so an epic counts as landed only when the gate ledger holds an active Gate 5 row with explicit merge/landed approval semantics (not arbitrary non-landing text) whose UTC timestamp is **strictly after** (`>`) its last active Gate 4 row (or unambiguous later ledger order on a timestamp tie — never allowing an earlier Gate 5 tie to beat a subsequent Gate 4), keeping HLD `Status: Done` as the second signal.
   - Surface the reason `"(no HLD, no Gate 5 row)"` next to awaiting plan-only epics lacking both an HLD and a qualifying Gate 5 row.
4. **`#2622`, `#2544` (runner), & `#2626` (runner) — Remove `redirect_stdout` from quota gate, parse subagent JSON with `strict=False`, and propagate `auth_expired` stop handling:**
   - Replace `contextlib.redirect_stdout(buf)` inside `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:2185-2215` (`_invoke_quota_gate`) with a direct structured return or isolated subprocess execution so concurrent slot worker threads printing to `stdout` can never corrupt quota JSON parsing.
   - Pass `strict=False` to `json.loads` in the fenced subagent JSON extractor at `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:623-636` and verify raw-newline `plan_markdown` recovery in `OB3-ST-02`.
   - Update `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:2397-2406` so both pooled (`res_status in ("model_unavailable", "preflight_failed", "auth_expired")`) and direct (`pc.classify_dispatch_failure(...) in ("model_unavailable", "auth_expired")`) stop branches recognize `"auth_expired"`, checkpoint, and halt cleanly.

## Impact Analysis & Blast Radius

- `skills/dev-brainstorming/scripts/helper.js` (L50-L88: `window.brainstorm.choice`)
- `skills/dev-brainstorming/scripts/server.cjs` (L225-L240: WebSocket message persistence to `events`)
- `skills/dev-implementation/resources/scripts/check_task_contract.py` (L575-L615: `check_allowed` call to `_grounded_new_claims`)
- `scripts/back_pressure.py` (L136-L275: `has_landed`, `awaiting_epics`, output formatting)
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (L620-L640: fenced JSON extraction `strict=False`; L2175-L2230: `_invoke_quota_gate` removing `redirect_stdout`; L2394-L2420: `auth_expired` stop branch propagation)
- Downstream regression suites: `skills/dev-implementation/resources/scripts/test_check_task_contract.py`, `tests/test_pcb_back_pressure_integration.py`, `tests/test_lifecycle_runner.py`.

## Files

Allowed files:
- `skills/dev-brainstorming/scripts/helper.js`
- `skills/dev-brainstorming/scripts/server.cjs`
- `skills/dev-implementation/resources/scripts/check_task_contract.py`
- `scripts/back_pressure.py`
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `tests/test_ob3_lifecycle_and_companion_integration.py` (new)

Read-only context:
- `skills/dev-implementation/resources/scripts/test_check_task_contract.py`
- `tests/test_pcb_back_pressure_integration.py`
- `tests/test_lifecycle_runner.py`

## Decisions Already Made

- **Source (`skills/dev-brainstorming/scripts/server.cjs:234`)**: Currently checks `if (event.choice)`. Accept both `event.choice !== undefined` and `(event.type === 'choice' && event.value !== undefined)`, writing normalized JSON to `path.join(STATE_DIR, 'events')`.
- **Source (`skills/dev-implementation/resources/scripts/check_task_contract.py:585,595`)**: `known_planned` at L585 already computes `(prereq_files or set()) | (ancestor_new_files or set())`; pass `known_planned` into `_grounded_new_claims(check, entries, known_planned)` at L595.
- **Source (`scripts/back_pressure.py:136-260`)**: Reuse the already-merged, UTC-sorted ledger entries in `awaiting_epics` to track active Gate 5 rows with merge/landed approval wording (case-insensitive `merge` / `land`, excluding non-landing/keep/deferred text and revoked rows); treat an epic as landed only when a qualifying active Gate 5 row occurs strictly after its latest active Gate 4 row (using UTC timestamp `>` and ledger entry order to reject earlier timestamp ties), or when `_find_hld` has `Status: Done`. Keep `has_landed(primary_root, slug)` consistent with this check.
- **Source (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:2199`)**: Remove `with contextlib.redirect_stdout(buf):` completely; obtain quota result via structured return from `dev_config` / `persona_config` or subprocess stdout capture, keeping existing `_invoke_quota_gate` test injection hooks working when a test passes a custom `gate_fn` returning a dict/bool/int.

### BDD SCENARIOS

Covers: OB3-HP-04, OB3-EC-03, OB3-ST-02

```gherkin
Scenario: [OB3-HP-04] [Tier C - Integration] Visual companion choice() writes to events file and prerequisite (new) paths plus Gate 5 merge-landed state pass
  Given a running visual companion server.cjs and a client invoking window.brainstorm.choice("alpha")
  When the WebSocket message arrives at server.cjs
  Then the server appends a JSON line containing choice="alpha" to the session events file
  And check_task_contract.py --design accepts a (new) file inside a directory created by a prerequisite epic in prereq_files
  And back_pressure.py treats an epic without an HLD as landed only when GATE_LEDGER holds an active merge-or-landed Gate 5 row strictly after its last Gate 4 row

Scenario: [OB3-EC-03] [Tier C - Integration] back_pressure.py handles non-landing, revoked, timestamp-tied Gate 5 rows and prints no HLD reason
  Given a gate ledger with an active Gate 4 row for a plan-only epic lacking a valid merge-or-landed Gate 5 row strictly after Gate 4 (including non-landing text, revoked Gate 5, or earlier tied timestamp)
  When back_pressure.py computes awaiting epics and formats its status output
  Then the epic remains counted as awaiting with the explicit reason "(no HLD, no Gate 5 row)"

Scenario: [OB3-ST-02] [Tier C - Integration] lifecycle_runner runs quota gate without redirect_stdout, stops on auth_expired, and parses raw-newline plan JSON
  Given lifecycle_runner running _invoke_quota_gate concurrently with worker stdout prints, receiving auth_expired from dispatch, and decoding a fenced JSON block containing raw newlines in plan_markdown
  When the runner evaluates quotas, handles dispatch failure, and extracts the subagent JSON summary
  Then worker stdout is never swallowed, auth_expired triggers the checkpoint/halt branch, and strict=False recovers the multiline plan_markdown cleanly
```

## Verification

| ID | Phase | Command | Expect | Needs |
|---|---|---|---|---|
| V1 | RED | `python3 -m pytest -q --tb=short tests/test_ob3_lifecycle_and_companion_integration.py::test_ob3_hp_04_companion_prereq_and_gate5_landed` | exit 1; contains "FAILED" | — |
| V2 | RED | `python3 -m pytest -q --tb=short tests/test_ob3_lifecycle_and_companion_integration.py::test_ob3_ec_03_back_pressure_reason_without_hld_or_gate5` | exit 1; contains "FAILED" | — |
| V3 | RED | `python3 -m pytest -q --tb=short tests/test_ob3_lifecycle_and_companion_integration.py::test_ob3_st_02_quota_gate_no_redirect_stdout_race` | exit 1; contains "FAILED" | — |
| V4 | GREEN | `python3 -m pytest -q --tb=short tests/test_ob3_lifecycle_and_companion_integration.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short skills/dev-implementation/resources/scripts/test_check_task_contract.py tests/test_pcb_back_pressure_integration.py tests/test_lifecycle_runner.py` | exit 0; contains "passed" | — |
| V6 | TIER-B | `node --check skills/dev-brainstorming/scripts/helper.js && node --check skills/dev-brainstorming/scripts/server.cjs && ruff format --check skills/dev-implementation/resources/scripts/check_task_contract.py scripts/back_pressure.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_ob3_lifecycle_and_companion_integration.py && ruff check skills/dev-implementation/resources/scripts/check_task_contract.py scripts/back_pressure.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_ob3_lifecycle_and_companion_integration.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/web-quality-check/resources/scripts/run_safe_node_test.py skills/web-quality-check/resources/scripts/check_test_memory_hygiene.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py skills/dev-implementation/resources/scripts/check_task_contract.py scripts/back_pressure.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_ob3_lifecycle_and_companion_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V7 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ob3_lifecycle_and_companion_integration.py --junitxml=build/test-results/task_04_ob3.xml` | exit 0; results build/test-results/task_04_ob3.xml | — |

## Stop and Report If

- Any file outside `Allowed files` needs to be edited to make tests pass.
- `tests/test_pcb_back_pressure_integration.py` or `tests/test_lifecycle_runner.py` breaks due to an existing format or hook expectation.
- `node` is unavailable on `PATH` for the visual companion test.
- The companion server leaves an orphan `node` process running after the test finishes.
- Verification requires weakening an existing assertion.

## Dependencies & Blockers

- Blocked by: [Task 03](../../epic/obs_batch3_code_fixes/task_03_dispatch_auth_expired_and_auto_memory.md) (`auth_expired` status propagation into `lifecycle_runner.py`)

## Definition of Done

- [x] `helper.js` and `server.cjs` persist `window.brainstorm.choice()` events to the session `events` file (V1, V4, V6, V7) — V1 RED exit 1, V4 GREEN exit 0 (3 passed), V6 TIER-B exit 0, V7 TIER-C exit 0 (3 passed)
- [x] `check_task_contract.py` grounds `(new)` claims against `prereq_files | ancestor_new_files` (V1, V4, V5, V7) — V1 RED exit 1, V4 GREEN exit 0 (3 passed), V5 REGRESSION exit 0 (126 passed), V7 TIER-C exit 0 (3 passed)
- [x] `scripts/back_pressure.py` treats active post-Gate-4 Gate 5 rows as landed and reports `(no HLD, no Gate 5 row)` when unlanded (V1, V2, V4, V5, V7) — V1/V2 RED exit 1, V4 GREEN exit 0 (3 passed), V5 REGRESSION exit 0 (126 passed), V7 TIER-C exit 0 (3 passed)
- [x] `lifecycle_runner.py` evaluates quota without process-wide `redirect_stdout` and parses subagent JSON with `strict=False` (V3, V4, V5, V7) — V3 RED exit 1, V4 GREEN exit 0 (3 passed), V5 REGRESSION exit 0 (126 passed), V7 TIER-C exit 0 (3 passed)
- [x] Regression suites and TIER-B node/ruff checks pass cleanly (V5, V6) — V5 exit 0 (126 passed), V6 exit 0 (4 files formatted, ruff clean, mypy 17 files clean)
- [ ] Human review of Batch 3 code fixes completes (Gate 5)
