---
id: "task_02_fix_loop_granularity"
status: "done"
priority: "high"
assignee: null
epic: "gate4_throughput"
dueDate: null
created: "2026-12-01T17:30:00+07:00"
modified: "2026-12-01T11:12:38Z"
completedAt: "2026-12-01T11:12:38Z"
labels: ["review", "triage"]
order: "a02"
---

# Task 02: Fix-Loop Breaker Counts Tagged Repeats Only

Epic: [gate4_throughput](../../epic/gate4_throughput/gate4_throughput.md)

## Requirement Analysis

`auto_triage_section` halts with `CIRCUIT_BREAKER_HALT (FIX_LOOP)` whenever a blocking finding of
round N names a file that had a `fixed in` decision in round N-1. Task files are long documents, so
an unrelated new finding in the same file trips the breaker; it halted 7 of 9 archived epics at
round 2. Make the breaker follow the documented criterion: a path fixed in the previous round that
is reported again with `[INCOMPLETE_FIX]` or `[NEW_REGRESSION]` in its Problem cell. Print which
findings were counted, and align the two reference documents that describe the rule.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `tests/test_g4t_fix_loop_granularity.py` (new)
- `skills/dev-lifecycle/references/governance-checklists.md`
- `skills/principal-review/references/document-triage.md`
- `skills/cross-model-review/references/review-triage.md`
- `skills/dev-lifecycle/references/autonomous-mode.md`
- `skills/dev-implementation/resources/scripts/test_run_external_review.py`

Read-only context:
- `.devtool/epic/gate4_throughput/gate4_throughput.md`
- `.devtool/epic/gate4_throughput/bdd_scenarios.md`
- `tests/test_lifecycle_runner.py`
- `tests/test_fpg_runner_personas.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The reviewer prompt already asks for the two tags (`run_external_review.py` `L1811-L1812`), so the
  breaker can rely on them instead of a path-only proxy.
- Precedence of the other breakers is unchanged; only the membership test for `fix_loop_paths`
  narrows.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/run_external_review.py` (3393 lines): `auto_triage_section` (`L2852-L2955`; `fix_loop_paths` at `L2878-L2888`,
    `FIX_LOOP` branch at `L2921-L2926`, return block at `L2949-L2955`); helpers `path_of`
    (`L2423-L2425`), `finding_rows` (`L2685-L2686`), `is_shared_contract_conflict` (`L2757-L2760`);
    caller `triage` (`L2958-L3084`, call at `L3041`).
  - `skills/dev-lifecycle/references/governance-checklists.md` (153 lines): halt criteria (`L30`)
    and circuit breakers (`L33`).
  - `skills/principal-review/references/document-triage.md` (91 lines): `FIX_LOOP` trigger (`L50`).
  - `skills/cross-model-review/references/review-triage.md` (50 lines): `FIX_LOOP` bullet (`L30`).
  - `skills/dev-lifecycle/references/autonomous-mode.md` (84 lines): `FIX_LOOP` table row (`L68`).
  - `skills/dev-implementation/resources/scripts/test_run_external_review.py` (1977 lines):
    `test_auto_triage_gate_classifications` (`L1503-L1665`), case 3 (`L1538-L1558`), which pins
    the retired path-only rule (`[SE-18]`).
  - `tests/test_g4t_fix_loop_granularity.py` (new): Tier C1 tests for the five covered scenarios.
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_run_external_review.py`,
  `tests/test_lifecycle_runner.py`, `tests/test_fpg_runner_personas.py`,
  `tests/test_tto_external_review.py`, `tests/test_trc_runner_and_acceptance.py`,
  `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (parses the `- **Action**:` line).
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: 100% of the changed lines in `auto_triage_section`.

### BDD SCENARIOS

Covers: G4T-HP-01, G4T-EC-01, G4T-EC-02, G4T-ST-01, G4T-AR-01

```gherkin
Scenario: [G4T-HP-01] [Tier C - Integration] A new untagged finding in a previously fixed file stays auto-fixable
Given review rounds where round 1 has an Important finding at "scripts/a.py:10" decided "fixed in abc1234" and round 2 has an Important finding at "scripts/a.py:200" whose Problem cell contains neither "[INCOMPLETE_FIX]" nor "[NEW_REGRESSION]"
When auto_triage_section(2, rounds, latest_round_2_rows) runs
Then the joined output contains "AUTO_FIX_ELIGIBLE" and does not contain "FIX_LOOP"

Scenario: [G4T-EC-01] [Tier C - Integration] A tagged repeat on a previously fixed path halts with FIX_LOOP
Given review rounds where round 1 has an Important finding at "scripts/a.py:10" decided "fixed in abc1234" and round 2 has an Important finding at "scripts/a.py:12" whose Problem cell starts with "[INCOMPLETE_FIX]"
When auto_triage_section(2, rounds, latest_round_2_rows) runs
Then the joined output contains "CIRCUIT_BREAKER_HALT (FIX_LOOP)" and "scripts/a.py"
And it contains a line starting with "- **Fix-loop findings**:" that lists the round 2 finding number

Scenario: [G4T-EC-02] [Tier C - Integration] A repeat tag on a path that was not fixed in the previous round is not a fix loop
Given review rounds where round 1 has an Important finding at "scripts/a.py:10" decided "fixed in abc1234" and round 2 has an Important finding at "scripts/b.py:5" whose Problem cell contains "[NEW_REGRESSION]"
When auto_triage_section(2, rounds, latest_round_2_rows) runs
Then the joined output contains "AUTO_FIX_ELIGIBLE" and does not contain "FIX_LOOP"

Scenario: [G4T-ST-01] [Tier C - Integration] Existing breaker precedence is unchanged
Given (a) round 2 rows holding one Important finding under "shared-contracts/api_contract.md" and one tagged "[INCOMPLETE_FIX]" finding on a path fixed in round 1, and (b) round 3 rows holding one Critical finding on a path never fixed before
When auto_triage_section runs for (a) with number 2 and for (b) with number 3 and max_rounds 3
Then (a) contains "CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)" and not "(FIX_LOOP)"
And (b) contains "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL_REMAINING)"

Scenario: [G4T-AR-01] [Tier C - Integration] Repeat tags are matched literally and only in the Problem cell
Given review rounds where round 1 fixed "scripts/a.py" and round 2 has Important findings on "scripts/a.py" whose Problem cells are "incomplete fix of the guard", "[incomplete_fix] lower case" and "see [INCOMPLETE_FIX] in Location" with the tag present only in the Location cell of the third
When auto_triage_section(2, rounds, latest_round_2_rows) runs
Then the joined output contains "AUTO_FIX_ELIGIBLE" and does not contain "FIX_LOOP"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_fix_loop_granularity.py::test_g4t_hp_01_untagged_finding_in_fixed_file_stays_auto_fixable` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_fix_loop_granularity.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m unittest skills/dev-implementation/resources/scripts/test_run_external_review.py && python3 -m pytest -q --tb=short --maxfail=3 tests/test_lifecycle_runner.py tests/test_fpg_runner_personas.py tests/test_tto_external_review.py tests/test_trc_runner_and_acceptance.py` | exit 0 | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/dev-implementation/resources/scripts/run_external_review.py skills/dev-implementation/resources/scripts/test_run_external_review.py && ruff format --check skills/dev-implementation/resources/scripts/run_external_review.py skills/dev-implementation/resources/scripts/test_run_external_review.py tests/test_g4t_fix_loop_granularity.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/dev-implementation/resources/scripts/run_external_review.py skills/dev-implementation/resources/scripts/test_run_external_review.py tests/test_g4t_fix_loop_granularity.py --ignore-missing-imports --follow-imports=silent && python3 "$D3NEXUS_KIT/skills/doc_quality_check/resources/scripts/check_document.py" skills/dev-lifecycle/references/governance-checklists.md skills/principal-review/references/document-triage.md skills/cross-model-review/references/review-triage.md skills/dev-lifecycle/references/autonomous-mode.md` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_fix_loop_granularity.py --junitxml=build/test-results/g4t_task_02.xml` | exit 0; results build/test-results/g4t_task_02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-implementation/resources/scripts/run_external_review.py` `L2878-L2888`)**: `fix_loop_paths` is built when `len(rounds) >= 2 and blocking_rows`:
  `prev_fixed_paths = {path_of(prev[2]) for prev in finding_rows(rounds[-2][1]) if prev[4].startswith("fixed in ")}`,
  then every blocking row whose `path_of(row[2])` is in that set is appended. Row cells are
  `[number, severity, location, problem, decision]`; `BLOCKING = ("Critical", "Important")` (`L592`).
- **Source (`L2890-L2955`)**: branch order is no blocking rows, then `contract_conflict_rows`, then
  `fix_loop_paths`, then `number >= max_rounds and critical_rows`, then `number >= max_rounds`, else
  `AUTO_FIX_ELIGIBLE`. The function returns exactly five lines: `## Auto-Triage Gate`, an empty line,
  `- **Action**: ...`, `- **Round**: ...`, `- **Directive**: ...`.
- **New contract — tag test**: add module constant
  `FIX_LOOP_TAG_RE = re.compile(r"\[(?:INCOMPLETE_FIX|NEW_REGRESSION)\]")`. A blocking row joins
  the fix loop only when `path_of(row[2]) in prev_fixed_paths` **and** `FIX_LOOP_TAG_RE.search(row[3])`.
  Matching is case-sensitive and looks at the Problem cell (`row[3]`) only.
- **New contract — reporting**: keep `fix_loop_paths` (deduplicated, in row order) for the directive
  text and also collect `fix_loop_rows` as `(row[0], path)` pairs. When the action is
  `CIRCUIT_BREAKER_HALT (FIX_LOOP)`, append one line after the directive:
  `- **Fix-loop findings**: #<row[0]> (<path>), #<row[0]> (<path>)`. For every other action the
  return value keeps its five lines.
- **New contract — unchanged precedence**: the branch order above stays as it is.
- **New contract — documents**: in `governance-checklists.md` `L33` replace the clause "if a file
  marked `fixed in <sha>` in Round `N-1` is flagged `Critical`/`Important` in Round `N`" with wording
  that requires the same file to be reported again **with** `[INCOMPLETE_FIX]` or `[NEW_REGRESSION]`,
  and state that an untagged finding in a previously fixed file is a new finding. Apply the same
  wording to `document-triage.md` `L50`, to `review-triage.md` `L30` and to the `FIX_LOOP` row of
  the table in `autonomous-mode.md` `L68`. `L30` of `governance-checklists.md` already states the
  tagged criterion and stays.
- **Source (`test_run_external_review.py` `L1538-L1558`)**: case 3 of
  `test_auto_triage_gate_classifications` records round 1 with
  `| 1 | Important | src/a.py:10 | missing check | fixed in 2222222 |` and round 2 with
  `| 1 | Important | src/a.py:14 | still broken |  |`, then asserts `CIRCUIT_BREAKER_HALT` is in
  the triage output. The round 2 row has no repeat tag, so it pins the retired path-only rule.
- **New contract — pinned test**: change only that round 2 row to
  `| 1 | Important | src/a.py:14 | [INCOMPLETE_FIX] still broken |  |` and reword the comment at
  `L1538` to say the finding is a tagged repeat. The assertion at `L1558` and every other case of
  the test stay as they are.
- **New contract — tests**: each test docstring starts with its bracketed scenario ID; tests call
  `auto_triage_section(number, rounds, latest)` directly, building `rounds` as
  `list[tuple[int, list[str]]]` of Markdown table lines accepted by `finding_rows`, and assert on
  `"\n".join(result)`. The module is loaded by path with `importlib.util` as the existing
  `tests/test_tto_external_review.py` does.

## Definition of Done

- [x] An untagged blocking finding on a previously fixed path yields `AUTO_FIX_ELIGIBLE` (V2, V5) — exit 0, 8 passed
- [x] A tagged repeat on a previously fixed path halts with `FIX_LOOP` and prints the `Fix-loop findings` line (V2, V5) — exit 0, 8 passed
- [x] Shared-contract and max-round breakers keep their precedence (V2, V5) — exit 0, 8 passed
- [x] All five assigned scenarios pass with JUnit XML at `build/test-results/g4t_task_02.xml` (V5) — exit 0, 8 passed, XML written
- [x] Existing review, runner and persona suites pass, with the pinned classification case now using a tagged repeat (V3) — exit 0, 74 unittest OK, 107 passed
- [x] `ruff`, `ruff format --check`, `mypy` and `check_document.py` pass for the Allowed files (V4) — exit 0

## Dependencies & Blockers

- Blocked by [Task 01](../../epic/gate4_throughput/task_01_restore_green_baseline.md).

## References & Rollback

- Reference HLD: [gate4_throughput.md](../../epic/gate4_throughput/gate4_throughput.md)
- Rollback: revert `skills/dev-implementation/resources/scripts/run_external_review.py`, the pinned row in `test_run_external_review.py` and the four reference documents, delete `tests/test_g4t_fix_loop_granularity.py`.
