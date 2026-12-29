---
id: "task_04_companion_contracts_backpressure_and_runner_quota"
status: "todo"
priority: "high"
assignee: null
epic: "obs_batch3_code_fixes"
dueDate: null
created: "2026-12-29T08:35:00+07:00"
modified: "2026-12-29T08:35:00+07:00"
completedAt: null
labels: ["concurrency", "contracts", "lifecycle"]
order: "04"
review_tier: "full"
---

# Task 04: Visual Companion, Prereq Grounding, Back-Pressure and Quota Gate

## Epic Reference

- **HLD**: [obs_batch3_code_fixes.md](../epic/obs_batch3_code_fixes/obs_batch3_code_fixes.md)
- **Source Spec**: [2026-12-28-obs-batch3-code-fixes-design.md](../epic/obs_batch3_code_fixes/2026-12-28-obs-batch3-code-fixes-design.md)
- **BDD Suite**: [bdd_scenarios.md](../epic/obs_batch3_code_fixes/bdd_scenarios.md)
- **Observations**: `#2607`, `#2609`, `#2553`, `#2622`, `#2544` (runner `strict=False` JSON parse)

## Requirement Analysis

1. **`#2607` — Visual companion `window.brainstorm.choice(value)` reaches `events` file:**
   - Update `skills/dev-brainstorming/scripts/helper.js` `window.brainstorm.choice(value)` to send `{ type: 'choice', choice: value, value }`.
   - Update `skills/dev-brainstorming/scripts/server.cjs:234` to persist events when `event.choice !== undefined || (event.type === 'choice' && event.value !== undefined)` (normalizing `choice: event.choice ?? event.value`).
2. **`#2609` — Ground `(new)` paths against prerequisite-epic files:**
   - Update `skills/dev-implementation/resources/scripts/check_task_contract.py:595` to pass `(prereq_files or set()) | (ancestor_new_files or set())` to `_grounded_new_claims`.
3. **`#2553` — `scripts/back_pressure.py` counts active Gate 5 rows as landed & explains unlanded entries:**
   - Update `scripts/back_pressure.py` (`has_landed` and `awaiting_epics`) so an epic counts as landed when the gate ledger holds an active Gate 5 row later than its last active Gate 4 row, keeping HLD `Status: Done` as the second signal.
   - Surface the reason `"(no HLD, no Gate 5 row)"` next to awaiting plan-only epics lacking both an HLD and a Gate 5 row.
4. **`#2622` & `#2544` (runner part) — Remove process-wide `redirect_stdout` from `lifecycle_runner.py` quota gate & parse subagent JSON with `strict=False`:**
   - Replace `contextlib.redirect_stdout(buf)` inside `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:2185-2215` (`_invoke_quota_gate`) with a direct structured return or isolated subprocess execution so concurrent slot worker threads printing to `stdout` can never corrupt quota JSON parsing.
   - Pass `strict=False` to `json.loads` when parsing fenced subagent JSON summary blocks inside `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` so raw newlines inside `plan_markdown` do not drop a complete plan.

## Impact Analysis & Blast Radius

- `skills/dev-brainstorming/scripts/helper.js` (L50-L88: `window.brainstorm.choice`)
- `skills/dev-brainstorming/scripts/server.cjs` (L225-L240: WebSocket message persistence to `events`)
- `skills/dev-implementation/resources/scripts/check_task_contract.py` (L575-L615: `check_allowed` call to `_grounded_new_claims`)
- `scripts/back_pressure.py` (L136-L275: `has_landed`, `awaiting_epics`, output formatting)
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (L620-L640: fenced JSON extraction `strict=False`; L2175-L2230: `_invoke_quota_gate` removing `redirect_stdout`)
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
- **Source (`scripts/back_pressure.py:136-260`)**: Reuse the already-merged, UTC-sorted ledger entries in `awaiting_epics` to track the latest active Gate 5 row per epic; treat an epic as landed when its latest active Gate 5 timestamp is greater than or equal to its latest active Gate 4 timestamp (and not revoked), or when `_find_hld` has `Status: Done`. Keep `has_landed(primary_root, slug)` consistent with this check.
- **Source (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:2199`)**: Remove `with contextlib.redirect_stdout(buf):` completely; obtain quota result via structured return from `dev_config` / `persona_config` or subprocess stdout capture, keeping existing `_invoke_quota_gate` test injection hooks working when a test passes a custom `gate_fn` returning a dict/bool/int.

### BDD SCENARIOS

Covers: OB3-HP-04, OB3-EC-03, OB3-ST-02

```gherkin
Scenario: [OB3-HP-04] [Tier C - Integration] Visual companion choice() writes to events file and prerequisite (new) paths plus Gate 5 landed state pass
  Given a running visual companion server.cjs and a client invoking window.brainstorm.choice("alpha")
  When the WebSocket message arrives at server.cjs
  Then the server appends a JSON line containing choice="alpha" to the session events file
  And check_task_contract.py --design accepts a (new) file inside a directory created by a prerequisite epic in prereq_files
  And back_pressure.py treats an epic without an HLD as landed when GATE_LEDGER holds an active Gate 5 row after its last Gate 4 row

Scenario: [OB3-EC-03] [Tier C - Integration] back_pressure.py prints no HLD and no Gate 5 reason for unlanded plan-only epics
  Given a gate ledger with an active Gate 4 row for a plan-only epic that has neither an HLD nor a subsequent Gate 5 row
  When back_pressure.py computes awaiting epics and formats its status output
  Then the epic remains counted as awaiting with the explicit reason "(no HLD, no Gate 5 row)"

Scenario: [OB3-ST-02] [Tier C - Integration] lifecycle_runner quota gate operates without process-wide redirect_stdout while concurrent threads print
  Given lifecycle_runner running _invoke_quota_gate while a background worker thread concurrently writes lines to sys.stdout
  When the quota gate evaluates persona quotas
  Then worker stdout output is never swallowed into the quota JSON buffer and quota parsing succeeds deterministically
```

## Verification

| ID | Phase | Command | Expect | Needs |
|---|---|---|---|---|
| V1 | RED | `python3 -m pytest -q --tb=short tests/test_ob3_lifecycle_and_companion_integration.py::test_ob3_hp_04_companion_prereq_and_gate5_landed` | exit 1; contains "FAILED" | — |
| V2 | RED | `python3 -m pytest -q --tb=short tests/test_ob3_lifecycle_and_companion_integration.py::test_ob3_ec_03_back_pressure_reason_without_hld_or_gate5` | exit 1; contains "FAILED" | — |
| V3 | RED | `python3 -m pytest -q --tb=short tests/test_ob3_lifecycle_and_companion_integration.py::test_ob3_st_02_quota_gate_no_redirect_stdout_race` | exit 1; contains "FAILED" | — |
| V4 | GREEN | `python3 -m pytest -q --tb=short tests/test_ob3_lifecycle_and_companion_integration.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short skills/dev-implementation/resources/scripts/test_check_task_contract.py tests/test_pcb_back_pressure_integration.py tests/test_lifecycle_runner.py` | exit 0; contains "passed" | — |
| V6 | TIER-B | `node --check skills/dev-brainstorming/scripts/helper.js && node --check skills/dev-brainstorming/scripts/server.cjs && ruff format --check skills/dev-implementation/resources/scripts/check_task_contract.py scripts/back_pressure.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_ob3_lifecycle_and_companion_integration.py && ruff check skills/dev-implementation/resources/scripts/check_task_contract.py scripts/back_pressure.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_ob3_lifecycle_and_companion_integration.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/web-quality-check/resources/scripts/run_safe_node_test.py skills/web-quality-check/resources/scripts/check_test_memory_hygiene.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py skills/dev-implementation/resources/scripts/check_task_contract.py scripts/back_pressure.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_ob3_lifecycle_and_companion_integration.py --ignore-missing-imports` | exit 0 | — |
| V7 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ob3_lifecycle_and_companion_integration.py --junitxml=build/test-results/task_04_ob3.xml` | exit 0; results build/test-results/task_04_ob3.xml | — |

## Stop and Report If

- Any file outside `Allowed files` needs to be edited to make tests pass.
- `tests/test_pcb_back_pressure_integration.py` or `tests/test_lifecycle_runner.py` breaks due to an existing format or hook expectation.
- `node` is unavailable on `PATH` for the visual companion test.
- The companion server leaves an orphan `node` process running after the test finishes.
- Verification requires weakening an existing assertion.

## Dependencies & Blockers

- Blocked by: None (Wave 2, disjoint files from Tasks 01, 02, and 03)

## Definition of Done

- [ ] `helper.js` and `server.cjs` persist `window.brainstorm.choice()` events to the session `events` file (V1, V4, V6, V7)
- [ ] `check_task_contract.py` grounds `(new)` claims against `prereq_files | ancestor_new_files` (V1, V4, V5, V7)
- [ ] `scripts/back_pressure.py` treats active post-Gate-4 Gate 5 rows as landed and reports `(no HLD, no Gate 5 row)` when unlanded (V1, V2, V4, V5, V7)
- [ ] `lifecycle_runner.py` evaluates quota without process-wide `redirect_stdout` and parses subagent JSON with `strict=False` (V3, V4, V5, V7)
- [ ] Regression suites and TIER-B node/ruff checks pass cleanly (V5, V6)
- [ ] Human review of Batch 3 code fixes completes (Gate 5)
