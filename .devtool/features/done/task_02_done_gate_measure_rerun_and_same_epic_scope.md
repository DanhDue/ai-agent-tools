---
id: "task_02_done_gate_measure_rerun_and_same_epic_scope"
status: "done"
priority: "high"
assignee: null
epic: "tierc_provenance_done_gate_and_shift_left_replay"
dueDate: null
created: "2026-12-22T08:10:00+07:00"
modified: "2026-12-22T12:46:57Z"
completedAt: "2026-12-22T12:46:57Z"
labels: ["feature", "contract"]
order: "a02"
review_tier: "full"
---

# Task 02: Done-Gate Condition 4/5/8, MEASURE Derived Evidence, Rerun Diagnostics & Same-Epic SCOPE

Epic: [tierc_provenance_done_gate_and_shift_left_replay](../../epic/tierc_provenance_done_gate_and_shift_left_replay/tierc_provenance_done_gate_and_shift_left_replay.md)

## Requirement Analysis

Resolve six execution-time done-gate, measurement, parallel-slot rerun, and scope-lock defects (`#2191` Condition 5, `#2362`, `#2115`, `#2401`, `#2111`, `#2471`; `LCD-2`):

1. **`.devtool/`-only ancestor commits in Condition 5 (`#2191`, `#2362`)**:
   - In `skills/dev-implementation/resources/scripts/task_contract.py` (`evaluate_done_gate`, `L1537-L1549`), when `red.get("head") != verify.get("head")`, accept the pair ONLY if:
     - `red_head` is a git ancestor of `verify_head`;
     - `git rev-list --parents --max-count=21 <red_head>..<verify_head>` returns `<= 20` commits and ZERO merge commits (every line has at most 2 SHAs: `<commit> <parent>`);
     - for EVERY commit SHA in that bounded list, `git show --pretty=format: --name-only <sha>` lists ONLY paths starting with `.devtool/` (catching edit+revert pairs that vanish from endpoint `git diff`); and
     - every `RED` row's command and expectation in `red["rows"]` matches the current task table.
   - Otherwise fail closed with `"condition 5: red and verify were recorded on different commits"`.
2. **`(derived)` `Evidence files:` & measurement-only tasks across all readers (`#2115`, `#2401`)**:
   - In `skills/dev-implementation/resources/scripts/task_contract.py` (`parse_evidence_files`, `L279-L315`), parse an optional `(derived)` marker on `Evidence files:` bullets (`derived: bool = False`).
   - In `evaluate_done_gate` Condition 8 (`L1566-L1579`) AND `skills/dev-implementation/resources/scripts/audit_epic.py` (`audit_evidence`, `L155-L167`): bind non-derived entries to `runs["measure"]["evidence_digests"]` and bind `(derived)` entries to `runs["verify"]["evidence_digests"]` (recorded by `run_task_checks.py verify`).
   - In `skills/dev-implementation/resources/scripts/run_task_checks.py` (`L887-L898`), during `measure --resume`, verify cached digests ONLY for non-derived `Evidence files:` entries (`not entry.derived`) so derived artefacts produced after `measure` never force re-measuring.
   - In `evaluate_done_gate` Condition 4 (`L1522-L1534`), Condition 5 (`L1541`), and `audit_epic.py` (`audit_evidence`, `L186`): accept `verify.get("patch_id") is None` (and exempt `red["tree"] == verify["tree"]` when `red["finished"] <= verify["started"]`) when `needs_measure` is `True`, the `measure` run passed, and at least one declared `Evidence files:` artefact exists and is non-empty (`#2401`).
3. **Persistent `rerun_after_failure` & shared-test-state diagnostics (`#2111`)**:
   - In `skills/dev-implementation/resources/scripts/run_task_checks.py` (`run`, `L866-L945`), preserve `rerun_after_failure: True` and cumulative `prior_failed_rows` across subsequent passing `verify` reruns (fail -> pass -> pass) for the same contract, resetting only when a fresh `red` run is recorded (`runs["red"]["finished"]` advances) or the evidence file is cleared. When `D3NEXUS_SLOT` is set, attach `"shared_state_diagnostic"` noting the active slot token.
4. **Same-epic `(new)` test file exemption in `SCOPE` (`#2471`, `LCD-2`)**:
   - In `skills/dev-implementation/resources/scripts/run_task_checks.py` (`scope_row`, `L729-L770`), accept `current_task_stem: str` explicitly (never `layout.task_id`, which does not exist on `EpicLayout`). Collect exact `(new)` test paths ONLY from completed (`status: "done"`) predecessor `task_*.md` files in `.devtool/epic/<epic_dir>/` whose committed evidence (`evidence/<pred_stem>.json`) confirms creation; reject future-task declarations and pre-epic tracked files matched by broad globs. Exempt a modified tracked test file from `existing test modified without (amend)` ONLY when it is explicitly listed in the current task's `Allowed files` AND matches an eligible completed predecessor `(new)` entry. Pre-epic tracked test files remain strictly locked (`VINT-AR-04`).

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `skills/dev-implementation/resources/scripts/run_task_checks.py`
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `tests/test_tpdr_done_gate_and_scope_integration.py` (new)

Read-only context:
- `.devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/tierc_provenance_done_gate_and_shift_left_replay.md`
- `.devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/bdd_scenarios.md`
- `tests/test_vint_task_checks_integration.py`
- `tests/test_vint_audit_and_flag_integration.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Bounding the Condition 5 ancestor check to `<= 20` commits and `.devtool/`-only paths prevents arbitrary code commits from silently reusing stale RED evidence.
- Preserving `VINT-AR-04` ensures pre-epic test locks cannot be bypassed without `(amend)`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/task_contract.py` (`1788` lines): `parse_evidence_files` (`L279-L315`), `evaluate_done_gate` (`L1452-L1600`), plus new `_is_devtool_only_ancestor`.
  - `skills/dev-implementation/resources/scripts/run_task_checks.py` (`1047` lines): `scope_row` (`L729-L770`), `run` (`L866-L995`), plus new `_same_epic_new_test_patterns`.
  - `skills/dev-implementation/resources/scripts/audit_epic.py` (`761` lines): `patch_id` (`L102-L116`), `audit_evidence` (`L125-L190`).
- **Downstream Callers**: `tests/test_vint_task_checks_integration.py`, `tests/test_vint_audit_and_flag_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: TPDR-HP-02, TPDR-EC-02, TPDR-ST-02, TPDR-AR-02, TPDR-FR-02

```gherkin
Scenario: [TPDR-HP-02] [Tier C - Integration] Done gate accepts .devtool/-only ancestor commits on code tasks and (derived) Evidence files on RED: n/a measurement-only tasks
Given a temporary git repository with (a) a code-changing task recording RED, landing a ".devtool/"-only contract-amendment commit, editing code, and running verify, and (b) a "RED: n/a" measurement-only task declaring a MEASURE row, primary Evidence file ".devtool/epic/demo/evidence/raw.json", and derived Evidence file ".devtool/epic/demo/evidence/summary.md (derived)"
When "run_task_checks.py" ("red", "measure", "verify", "status") and "audit_epic.py" execute on (a) and (b)
Then "evaluate_done_gate" returns 0 problems for both: (a) passes Condition 5 across the ".devtool/"-only ancestor commit, and (b) passes Condition 4 with "patch_id is None", Condition 8 binding "raw.json" to measure and "summary.md" to verify, and "audit_epic.py" cleanly

Scenario: [TPDR-EC-02] [Tier C - Integration] Same-epic (new) test file is exempted from SCOPE (amend) while pre-epic tracked tests remain locked
Given a temporary git repository with a pre-epic tracked test "tests/test_legacy.py" and an epic where Task 01 created "tests/test_epic_shared.py" "(new)" and Task 02 lists "tests/test_epic_shared.py" in Allowed files without "(amend)"
When "run_task_checks.py verify" runs Task 02 after modifying "tests/test_epic_shared.py" only, and then after modifying "tests/test_legacy.py" without "(amend)"
Then modifying "tests/test_epic_shared.py" passes SCOPE with 0 violations, while modifying "tests/test_legacy.py" fails SCOPE with "existing test modified without (amend): tests/test_legacy.py"

Scenario: [TPDR-ST-02] [Tier C - Integration] run_task_checks verify preserves rerun_after_failure across repeated passing reruns and attaches slot diagnostics
Given a temporary git repository with "D3NEXUS_SLOT=1" set in the environment and a task whose REGRESSION row fails on attempt 1, passes on attempt 2, and passes again on attempt 3
When "run_task_checks.py verify" completes attempts 2 and 3
Then "evidence/<task_id>.json" preserves "rerun_after_failure": true and the prior failed row ID across both passing reruns (resetting only on a fresh RED run) and attaches the active slot serialization diagnostic

Scenario: [TPDR-AR-02] [Tier C - Integration] Condition 5 rejects non-.devtool/ commits, edit-plus-revert pairs, merge commits, or >20 commits between red.head and verify.head
Given a temporary git repository with a recorded RED run at commit C1 and subsequent histories containing (a) a commit modifying "src/app.py", (b) a commit modifying "src/app.py" followed by a revert commit so endpoint diff is empty, and (c) a merge commit between C1 and verify.head
When "task_contract.evaluate_done_gate" evaluates each history
Then Condition 5 fails closed on all three with "red and verify were recorded on different commits"

Scenario: [TPDR-FR-02] [Tier C - Integration] Design check flags MEASURE rows reading unwritten Evidence files and Condition 8 rejects missing or mismatched Evidence files
Given a temporary git repository with (a) a task whose MEASURE row reads an Evidence file not written by an earlier row and not tracked at HEAD, and (b) a task whose "(derived)" Evidence file is missing at status time
When "check_task_contract.py --design" evaluates (a) and "evaluate_done_gate" evaluates (b)
Then (a) flags the unwritten MEASURE input and (b) fails Condition 8 naming the missing derived Evidence file
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_tpdr_done_gate_and_scope_integration.py::test_tpdr_hp_02_done_gate_devtool_ancestor_derived_and_measure_only` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_tpdr_done_gate_and_scope_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_task_checks_integration.py tests/test_vint_audit_and_flag_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/task_contract.py skills/dev-implementation/resources/scripts/run_task_checks.py skills/dev-implementation/resources/scripts/audit_epic.py tests/test_tpdr_done_gate_and_scope_integration.py && ruff format --check skills/dev-implementation/resources/scripts/task_contract.py skills/dev-implementation/resources/scripts/run_task_checks.py skills/dev-implementation/resources/scripts/audit_epic.py tests/test_tpdr_done_gate_and_scope_integration.py && mypy skills/dev-implementation/resources/scripts/task_contract.py skills/dev-implementation/resources/scripts/run_task_checks.py skills/dev-implementation/resources/scripts/audit_epic.py tests/test_tpdr_done_gate_and_scope_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/tpdr-task-02.xml tests/test_tpdr_done_gate_and_scope_integration.py` | exit 0; results build/test-results/tpdr-task-02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-implementation/resources/scripts/task_contract.py:279-315,1452-1600`)**:
  - Extend `AllowedEntry` (or `EvidenceEntry`) with `derived: bool = False`, matching `(derived)` in `parse_evidence_files`.
  - Add `_is_devtool_only_ancestor(root: Path, red_head: str, verify_head: str, max_commits: int = 20) -> bool` using `git merge-base --is-ancestor`, `git rev-list --parents --max-count=21` (rejecting any merge commit with `> 1` parent), and `git show --pretty=format: --name-only <sha>` per commit.
  - Accept `verify.get("patch_id") is None` in Condition 4 (and exempt `red["tree"] == verify["tree"]` at `L1541` when `red["finished"] <= verify["started"]`) when `needs_measure` is True, `runs["measure"].get("passed") is True`, and `parse_evidence_files(task_text)` is non-empty with all files existing and non-empty.
- **Source (`skills/dev-implementation/resources/scripts/run_task_checks.py:729-770,866-995`, `LCD-2`)**:
  - Add `_same_epic_new_test_patterns(layout: EpicLayout, current_task_stem: str) -> list[str]` reading exact `(new)` entries ONLY from `status: "done"` predecessor `.devtool/epic/<epic_dir>/task_*.md` files with committed `evidence/<pred_stem>.json` creation proof (excluding `current_task_stem` and any future/non-done task).
  - Record `evidence_digests` during `verify` for `(derived)` files, skip `(derived)` entries in `measure --resume` (`L887-L898`), and preserve `rerun_after_failure: True` + cumulative `prior_failed_rows` + `shared_state_diagnostic` across repeated passing `verify` reruns until `runs["red"]["finished"]` advances.

## Definition of Done

- [x] Condition 5 accepts `.devtool/`-only ancestor commits (`<= 20`) with unchanged RED rows and rejects non-`.devtool/` commits (V2, V5) — exit 0, 12 passed
- [x] Condition 4 & `audit_epic.py` accept measurement-only tasks with valid `MEASURE` + `Evidence files:`, and Condition 8 supports `(derived)` evidence digests (V2, V3, V5) — exit 0, 12+60 passed
- [x] `run_task_checks.py verify` records `rerun_after_failure: true` and shared-test-state diagnostics on rerun pass (V2, V5) — exit 0, 12 passed
- [x] `scope_row` exempts same-epic `(new)` test files declared in `Allowed files` while keeping `VINT-AR-04` pre-epic locks green (V2, V3, V5) — exit 0, 12+60 passed
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (V4) — exit 0, 0 issues

## Dependencies & Blockers

- Blocked by: none (Wave 1)

## References & Rollback

- Rollback: revert the Task 02 commit; no external state is altered.
