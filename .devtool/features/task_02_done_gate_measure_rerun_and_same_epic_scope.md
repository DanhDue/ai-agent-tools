---
id: "task_02_done_gate_measure_rerun_and_same_epic_scope"
status: "todo"
priority: "high"
assignee: null
epic: "tierc_provenance_done_gate_and_shift_left_replay"
dueDate: null
created: "2026-12-22T08:10:00+07:00"
modified: null
completedAt: null
labels: ["feature", "contract"]
order: "a02"
review_tier: "full"
---

# Task 02: Done-Gate Condition 4/5/8, MEASURE Derived Evidence, Rerun Diagnostics & Same-Epic SCOPE

Epic: [tierc_provenance_done_gate_and_shift_left_replay](../epic/tierc_provenance_done_gate_and_shift_left_replay/tierc_provenance_done_gate_and_shift_left_replay.md)

## Requirement Analysis

Resolve six execution-time done-gate, measurement, parallel-slot rerun, and scope-lock defects (`#2191` Condition 5, `#2362`, `#2115`, `#2401`, `#2111`, `#2471`; `LCD-2`):

1. **`.devtool/`-only ancestor commits in Condition 5 (`#2191`, `#2362`)**:
   - In `skills/dev-implementation/resources/scripts/task_contract.py` (`evaluate_done_gate`, `L1537-L1549`), when `red.get("head") != verify.get("head")`, accept the pair if:
     - `red_head` is a git ancestor of `verify_head`;
     - `git rev-list --max-count=21 <red_head>..<verify_head>` returns `<= 20` commits;
     - every file touched across `red_head..verify_head` starts with `.devtool/`; and
     - every `RED` row's command and expectation in `red["rows"]` matches the current task table.
   - Otherwise fail closed with `"condition 5: red and verify were recorded on different commits"`.
2. **`(derived)` `Evidence files:` & measurement-only tasks (`#2115`, `#2401`)**:
   - In `skills/dev-implementation/resources/scripts/task_contract.py` (`parse_evidence_files`, `L279-L315`), parse an optional `(derived)` marker on `Evidence files:` bullets (storing `derived: bool = False` on the entry dataclass).
   - In `evaluate_done_gate` Condition 8 (`L1566-L1579`): non-derived entries remain bound to `runs["measure"]["evidence_digests"]`, while `(derived)` entries are verified as non-empty and bound to `runs["verify"]["evidence_digests"]` (recorded by `run_task_checks.py verify`).
   - In `evaluate_done_gate` Condition 4 (`L1522-L1534`) and `skills/dev-implementation/resources/scripts/audit_epic.py` (`audit_evidence`, `L125-L190`): accept `verify.get("patch_id") is None` when `needs_measure` is `True`, the `measure` run passed, and at least one declared `Evidence files:` artefact exists and is non-empty (`#2401`).
3. **`rerun_after_failure` & shared-test-state diagnostics (`#2111`)**:
   - In `skills/dev-implementation/resources/scripts/run_task_checks.py` (`run`, `L866-L995`), before overwriting `evidence["runs"]["verify"]`, inspect any prior `verify` run in the evidence file: if any row that previously failed now passes, record `"rerun_after_failure": True`, `"prior_failed_rows": [...]`, and when `D3NEXUS_SLOT` is set, attach `"shared_state_diagnostic"` noting the active slot token.
4. **Same-epic `(new)` test file exemption in `SCOPE` (`#2471`, `LCD-2`)**:
   - In `skills/dev-implementation/resources/scripts/run_task_checks.py` (`scope_row`, `L729-L770`), collect `(new)` paths declared by sibling `task_*.md` files in `.devtool/epic/<epic_dir>/` (excluding the current task). When a tracked test file modified in the slot is explicitly listed in the current task's `Allowed files` AND matches a same-epic `(new)` declaration from an earlier task, exempt it from `existing test modified without (amend)`. Pre-epic tracked test files remain strictly locked (`VINT-AR-04`).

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
Scenario: [TPDR-HP-02] [Tier C - Integration] Done gate accepts .devtool/-only ancestor commits between red.head and verify.head, (derived) Evidence files, and measurement-only tasks
Given a temporary git repository with a task declaring a MEASURE row, a primary Evidence file ".devtool/epic/demo/evidence/raw.json", a derived Evidence file ".devtool/epic/demo/evidence/summary.md (derived)", and a ".devtool/"-only contract-amendment commit landed between the recorded RED head and verify head
When "run_task_checks.py measure", "run_task_checks.py verify", "run_task_checks.py status", and "audit_epic.py" execute
Then "evaluate_done_gate" returns 0 problems, Condition 4 accepts the measurement-only task with "patch_id is None", Condition 5 accepts the ".devtool/"-only ancestor commit, and Condition 8 binds "raw.json" to measure and "summary.md" to verify

Scenario: [TPDR-EC-02] [Tier C - Integration] Same-epic (new) test file is exempted from SCOPE (amend) while pre-epic tracked tests remain locked
Given a temporary git repository with a pre-epic tracked test "tests/test_legacy.py" and an epic where Task 01 created "tests/test_epic_shared.py" "(new)" and Task 02 lists "tests/test_epic_shared.py" in Allowed files without "(amend)"
When "run_task_checks.py verify" runs Task 02 after modifying "tests/test_epic_shared.py" only, and then after modifying "tests/test_legacy.py" without "(amend)"
Then modifying "tests/test_epic_shared.py" passes SCOPE with 0 violations, while modifying "tests/test_legacy.py" fails SCOPE with "existing test modified without (amend): tests/test_legacy.py"

Scenario: [TPDR-ST-02] [Tier C - Integration] run_task_checks verify records rerun_after_failure and shared-test-state diagnostics when a previously failing row passes on rerun
Given a temporary git repository with "D3NEXUS_SLOT=1" set in the environment and a task whose REGRESSION row fails on the first "run_task_checks.py verify" attempt and passes on the second attempt
When "run_task_checks.py verify" completes the second attempt
Then "evidence/<task_id>.json" records "rerun_after_failure": true, lists the prior failed row ID, and attaches the active slot serialization diagnostic

Scenario: [TPDR-AR-02] [Tier C - Integration] Condition 5 rejects a non-.devtool/ commit or >20 commits between red.head and verify.head
Given a temporary git repository with a recorded RED run at commit C1 and a subsequent commit C2 modifying "src/app.py" (outside ".devtool/") before "run_task_checks.py verify" runs at C2
When "task_contract.evaluate_done_gate" runs
Then Condition 5 fails with "red and verify were recorded on different commits" because C2 touched a path outside ".devtool/"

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
  - Add `_is_devtool_only_ancestor(root: Path, red_head: str, verify_head: str, max_commits: int = 20) -> bool` using `git merge-base --is-ancestor`, `git rev-list --max-count=21`, and `git diff --name-only <red_head>..<verify_head>`.
  - Accept `verify.get("patch_id") is None` in Condition 4 when `needs_measure` is True, `runs["measure"].get("passed") is True`, and `parse_evidence_files(task_text)` is non-empty with all files existing and non-empty.
- **Source (`skills/dev-implementation/resources/scripts/run_task_checks.py:729-770,866-995`, `LCD-2`)**:
  - Add `_same_epic_new_test_patterns(layout: EpicLayout) -> list[str]` reading `(new)` entries from sibling `.devtool/epic/<epic_dir>/task_*.md` files (excluding `layout.task_id`).
  - Record `evidence_digests` during `verify` for `(derived)` files, and record `rerun_after_failure: True` + `prior_failed_rows` + `shared_state_diagnostic` when a previously failing row passes on rerun.

## Definition of Done

- [ ] Condition 5 accepts `.devtool/`-only ancestor commits (`<= 20`) with unchanged RED rows and rejects non-`.devtool/` commits (V2, V5)
- [ ] Condition 4 & `audit_epic.py` accept measurement-only tasks with valid `MEASURE` + `Evidence files:`, and Condition 8 supports `(derived)` evidence digests (V2, V3, V5)
- [ ] `run_task_checks.py verify` records `rerun_after_failure: true` and shared-test-state diagnostics on rerun pass (V2, V5)
- [ ] `scope_row` exempts same-epic `(new)` test files declared in `Allowed files` while keeping `VINT-AR-04` pre-epic locks green (V2, V3, V5)
- [ ] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (V4)

## Dependencies & Blockers

- Blocked by: none (Wave 1)

## References & Rollback

- Rollback: revert the Task 02 commit; no external state is altered.
