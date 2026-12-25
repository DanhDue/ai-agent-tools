---
id: "task_02_evidence_rules"
status: "done"
priority: "high"
assignee: null
epic: "gate_parity_round2"
dueDate: null
created: "2026-12-25T00:00:00Z"
modified: "2026-12-25T05:08:53Z"
completedAt: "2026-12-25T05:08:53Z"
labels: ["feature", "contract"]
order: "a02"
review_tier: "full"
---

# Task 02: Evidence Rules

Epic: [gate_parity_round2](../../epic/gate_parity_round2/gate_parity_round2.md)

## Requirement Analysis

Three rules about evidence differ between the gates or are missing (Units 4 and 7 of the spec):

1. **One scenario ID, one test**: the done gate of a task accepts an ID on two different test cases, and only the final gate refuses it. Both use one function after this task.
2. **Contract acknowledgement**: a commit of `.agents/contract_sync.json` between RED and verify breaks the RED proof, although it changes no code. It counts like a `.devtool/` commit (`[SE-02]`).
3. **Line ranges**: the audit names an amended test and its reason, but not what changed. It prints the changed lines of the base beside the reason.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/result_reports.py`
- `skills/dev-implementation/resources/scripts/check_bdd_traceability.py`
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `tests/test_vint_audit_and_flag_integration.py` (amend) — `test_vint_hp_03_amend_bullet_authorises_a_changed_assertion_and_raises_the_flag` pins the audit line that gains the changed lines
- `tests/test_gpr_evidence_rules_integration.py` (new)

Read-only context:
- `.devtool/epic/gate_parity_round2/gate_parity_round2.md`
- `.devtool/epic/gate_parity_round2/bdd_scenarios.md`
- `.devtool/epic/gate_parity_round2/2026-12-25-gate-parity-round2-design.md`
- `tests/vint_support.py`
- `tests/dtrp_support.py`
- `tests/test_tpdr_done_gate_and_scope_integration.py`
- `tests/test_fpg_english_only_and_ownership.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The normalisation of case names moves without a change. A second version of it would let the two gates drift apart again.
- The lock on existing tests, its kinds and its exit codes stay as they are. Only the text of an authorised change grows.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `0689f829`; an earlier task may have moved them, the symbol names stay):
  - `skills/dev-implementation/resources/scripts/result_reports.py`: after the function at `L125-L127`, which decides whether a case belongs to an identifier.
  - `skills/dev-implementation/resources/scripts/check_bdd_traceability.py`: `ID_SHAPE` (`L37`), the two suffix patterns (`L336-L337`), `_normalize_case_name` (`L340-L374`), `report_results` (`L377-L436`, duplicate block `L400-L409`).
  - `skills/dev-implementation/resources/scripts/task_contract.py`: the import (`L31`), `ExistingTestChange` (`L120-L122`), `_line_change_kind` (`L1298-L1323`), `existing_test_modifications` (`L1347-L1380`), `_is_devtool_only_ancestor` (`L1462-L1540`), `evaluate_done_gate` (`L1567-L1748`, condition 6).
  - `skills/dev-implementation/resources/scripts/audit_epic.py`: `audit_existing_tests` (`L471-L489`).
  - `tests/test_vint_audit_and_flag_integration.py`: `test_vint_hp_03_amend_bullet_authorises_a_changed_assertion_and_raises_the_flag` (`L201-L225`).
- **Downstream Callers**: `run_task_checks.py`, `sync_task_status.py`, `lifecycle_runner.py` and `audit_epic.py` call `evaluate_done_gate`; `sync_task_status.py:60` and `check_epic_readiness.py:596` read `ID_SHAPE` from `check_bdd_traceability`. Suites: the ones in the rows V3 to V5. Suites that name a changed symbol: `skills/dev-implementation/resources/scripts/test_replay_and_measure.py`, `tests/test_phase2a_validator_parity.py`, `tests/test_task_contract_ergonomics_e2e.py`, `tests/test_v142_task_contract_and_dispatch.py`, `tests/test_vint_amend_and_test_lock_integration.py`, `tests/test_vint_rust_routing_globs_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: GPR-HP-02, GPR-EC-02, GPR-ST-02, GPR-AR-02, GPR-FR-02

```gherkin
Scenario: [GPR-HP-02] [Tier C - Integration] a second test with the same scenario ID stops the task at its done gate
Given the demo task with a passing RED record, a fixed source file, and two test functions "test_demo_hp_01_app" and "test_demo_hp_01_other" in its test file
When "run_task_checks.py verify" and then "run_task_checks.py status" run
Then "status" exits with a code other than 0 and prints "condition 6: DEMO-HP-01: duplicate scenario ID tagged on 2 distinct test cases (tests.test_app_integration::test_demo_hp_01_app, tests.test_app_integration::test_demo_hp_01_other)"

Scenario: [GPR-EC-02] [Tier C - Integration] cases and repeats of one test are not duplicates
Given the demo task whose one test function "test_demo_hp_01_app" is parametrised with three values, and a JUnit report in which the case "[DEMO-HP-01] opens" of "tests/integration/a.spec.ts" appears three times
When the task runs through "verify" and "status", and "check_bdd_traceability.py tests --results" reads the report
Then "status" prints "done gate: PASS", and the second command exits 0 without the word "duplicate"

Scenario: [GPR-ST-02] [Tier C - Integration] a contract acknowledgement between RED and verify keeps the RED proof
Given the demo task with a passing RED record, and three cases of a commit before "verify": ".agents/contract_sync.json" alone, the same file with ".devtool/epic/demo/notes.md", and the same file with "src/other.py"
When the source file is fixed and "verify" and "status" run in each case
Then the first two cases print "done gate: PASS", and the third prints "condition 5: red and verify were recorded on different commits"

Scenario: [GPR-AR-02] [Tier C - Integration] the done gate and the final gate give the same answer about a duplicate
Given the report of "GPR-HP-02" with the two test cases for "DEMO-HP-01"
When "check_bdd_traceability.py tests --results" reads it
Then it exits 1 and prints the text that "status" prints after "condition 6: "

Scenario: [GPR-FR-02] [Tier C - Integration] the audit names the changed lines of an amended test
Given an epic that changes the lines 3, 4 and 8 of the old test "tests/test_old.py", once with an "(amend)" bullet and a reason in the task "task_01_demo" and once without
When "audit_epic.py --epic-dir demo --base main" runs in each case
Then the first exits 0 and prints "tests/test_old.py — amended, authorised by task_01_demo: the limits are inclusive now (base lines 3-4, 8)", and the second exits 1 and prints "tests/test_old.py — unauthorised (changed-lines)"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gpr_evidence_rules_integration.py::test_gpr_hp_02_a_second_test_with_the_same_id_stops_the_done_gate` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gpr_evidence_rules_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_result_reports.py skills/dev-implementation/resources/scripts/test_check_bdd_traceability.py skills/dev-implementation/resources/scripts/test_run_task_checks.py skills/dev-implementation/resources/scripts/test_sync_task_status.py tests/test_tpdr_done_gate_and_scope_integration.py tests/test_tpdr_provenance_and_c2_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_audit_epic.py tests/test_vint_audit_and_flag_integration.py tests/test_vint_amend_and_test_lock_integration.py tests/test_vint_rust_routing_globs_integration.py tests/test_dtrp_audit_critic_integration.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_check_task_contract.py skills/dev-implementation/resources/scripts/test_check_epic_readiness.py tests/test_rpcph_parser_and_cli_flags_integration.py tests/test_v142_task_contract_and_dispatch.py tests/test_v142_review_contracts_and_title.py skills/dev-implementation/resources/scripts/test_replay_and_measure.py tests/test_phase2a_validator_parity.py tests/test_task_contract_ergonomics_e2e.py` | exit 0; contains "passed" | — |
| V6 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/result_reports.py skills/dev-implementation/resources/scripts/check_bdd_traceability.py skills/dev-implementation/resources/scripts/task_contract.py skills/dev-implementation/resources/scripts/audit_epic.py tests/test_vint_audit_and_flag_integration.py tests/test_gpr_evidence_rules_integration.py && ruff format --check skills/dev-implementation/resources/scripts/result_reports.py skills/dev-implementation/resources/scripts/check_bdd_traceability.py skills/dev-implementation/resources/scripts/task_contract.py skills/dev-implementation/resources/scripts/audit_epic.py tests/test_vint_audit_and_flag_integration.py tests/test_gpr_evidence_rules_integration.py && mypy skills/dev-implementation/resources/scripts/result_reports.py skills/dev-implementation/resources/scripts/check_bdd_traceability.py skills/dev-implementation/resources/scripts/task_contract.py skills/dev-implementation/resources/scripts/audit_epic.py tests/test_vint_audit_and_flag_integration.py tests/test_gpr_evidence_rules_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V7 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gpr-task-02.xml tests/test_gpr_evidence_rules_integration.py` | exit 0; results build/test-results/gpr-task-02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`check_bdd_traceability.py:37`, `:336-374`)**: `ID_SHAPE`, `_FLUTTER_VARIANT_SUFFIX` and `_RUST_PARAM_SUFFIX` move to `result_reports.py`, and `_normalize_case_name` moves there as `normalize_case_name`; their text does not change. `check_bdd_traceability.py` imports `ID_SHAPE` from `result_reports`, so the name stays importable from it.
- **New contract (`result_reports.duplicate_cases(cases: list[Case]) -> str | None`)**: the distinct pairs of `classname` and `normalize_case_name(name)`, in the order of the list. Fewer than two give `None`. Otherwise `duplicate scenario ID tagged on <n> distinct test cases (<classname>::<name>, ...)`, with the name alone when there is no class name. The caller passes the cases of one identifier.
- **Source (`check_bdd_traceability.py:400-409`)**: `report_results` appends `<identifier>: <text>` from `duplicate_cases`; its output does not change.
- **Source (`task_contract.py`, condition 6 of `evaluate_done_gate`)**: for each identifier of `verdicts(...)`, the line for a verdict that did not pass stays, and `condition 6: <identifier>: <text>` follows when `duplicate_cases` of the cases with `belongs(case, identifier)` returns a text. The cases are those that the condition reads today: the digests of the `TIER-C` rows.
- **New contract (`task_contract.CONTRACT_SYNC_FILE = ".agents/contract_sync.json"`)**: in `_is_devtool_only_ancestor` a path of a commit is allowed when it starts with `.devtool/` or equals this constant. The other rules of that function (linear history, the limit of commits, unchanged RED rows, own evidence file) do not change.
- **New contract (`ExistingTestChange.base_lines: str = ""`)**: last field, set only for the kind `changed-lines`: the line ranges of the base that the change removes or replaces, joined with `, `, for example `3-4, 8`. They come from the hunk headers of `git diff -U0` with the options that `_line_change_kind` uses (`-w`, `--ignore-blank-lines`, no renames, no text conversion). For a source file with inline tests, only lines from the first line of its test part count, and a range that starts before it is cut.
- **Source (`audit_epic.py:485`)**: the line becomes `<path> — amended, authorised by <stem>: <reason> (base lines <ranges>)`, or `(<kind>)` when there are no ranges, for example `(deleted)`. The line for an unauthorised change does not change.
- **Amended test**: the expected item of `test_vint_hp_03_...` gains ` (base lines 2)` at its end. Nothing else in that file changes.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_gpr_hp_02_...`) and in its docstring (`[GPR-HP-02] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario are parametrised or run in a loop inside it. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`). The demo task comes from `_build_code_task_repo`, `_commit_only`, `_tick_dod` and `_run_script` of `tests/test_tpdr_done_gate_and_scope_integration.py`, and the audited epic from `make_fixture_epic` of `tests/vint_support.py`.

## Definition of Done

- [x] Two test cases with one ID stop the task at its done gate, and the text names both (V2) — exit 0, 5 passed
- [x] Parametrised cases and repeats of one test count as one test (V2) — exit 0, 5 passed
- [x] `check_bdd_traceability.py --results` prints the same text as the done gate (V2) — exit 0, 5 passed
- [x] A commit of `.agents/contract_sync.json`, alone or with `.devtool/` files, keeps the RED proof, and one with another file does not (V2) — exit 0, 5 passed
- [x] The audit prints the changed lines of the base for an amended test; the line for an unauthorised change is unchanged (V2, V4) — exit 0, V2 5 passed; V4 audit suites passed
- [x] The suites of the callers pass (V3, V4, V5) — exit 0, V3 V4 V5 suites passed
- [x] The static checks pass on the files of this task (V6) — exit 0, ruff check, ruff format and mypy clean
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/gpr-task-02.xml` (V7) — exit 0, build/test-results/gpr-task-02.xml written

## Dependencies & Blockers

- None

## References & Rollback

- Reference HLD: [gate_parity_round2.md](../../epic/gate_parity_round2/gate_parity_round2.md)
- Reference BDD: [bdd_scenarios.md](../../epic/gate_parity_round2/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.
