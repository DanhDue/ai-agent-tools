---
id: "task_04_task_list_checks"
status: "done"
priority: "high"
assignee: null
epic: "gate_parity_round2"
dueDate: null
created: "2026-12-25T00:00:00Z"
modified: "2026-12-25T06:02:05Z"
completedAt: "2026-12-25T06:02:05Z"
labels: ["feature", "contract"]
order: "a04"
review_tier: "full"
---

# Task 04: Task List Checks

Epic: [gate_parity_round2](../../epic/gate_parity_round2/gate_parity_round2.md)

## Requirement Analysis

The design check accepts a browser test after one green run, cannot express a deleted file, and refuses the files of a new package (Units 5 and 6 of the spec):

1. **Repeats**: a task that adds or changes a Playwright spec needs one `GREEN` or `TIER-C` row that runs Playwright on it with `--repeat-each` of 3 or more.
2. **`(delete)`**: the marker says that a task only deletes a file. The done gate refuses the task while the file exists.
3. **New package**: a grounded `(new)` file whose parent folder does not exist grounds that folder, so the files deeper in a new package are accepted.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/check_task_contract.py`
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `tests/test_gpr_task_checks_integration.py` (new)

Read-only context:
- `.devtool/epic/gate_parity_round2/gate_parity_round2.md`
- `.devtool/epic/gate_parity_round2/bdd_scenarios.md`
- `.devtool/epic/gate_parity_round2/2026-12-25-gate-parity-round2-design.md`
- `skills/dev-implementation/resources/scripts/result_reports.py`
- `skills/dev-implementation/resources/scripts/run_task_checks.py`
- `tests/vint_support.py`
- `tests/test_tpdr_done_gate_and_scope_integration.py`
- `tests/test_fpg_english_only_and_ownership.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The rule reads the command as text. It does not start Playwright. It accepts a closed list of command forms and refuses every other command (`[SE-05]`). So it neither searches the arguments of another program for the words `playwright test` nor skips an option that it does not know. It reminds an author who forgot to repeat a spec; it does not prove that Playwright ran (Non-Goals).
- A wrapper such as `run_web_e2e.py` counts through its contract: the command to run stands behind `--test-cmd`, and the script stops with an error without this option. The kit's `run_playwright_harness.py` (`L322-L351`) has the same contract.
- Whether a spec belongs to Playwright is decided by three signals (`LCD-2`, `[SE-05]`), because the file name alone also fits Vitest and Jest.
- Epics past Gate 2 run the check with `--allow-existing-done-new` and are not asked again.
- `compute_execution_order.py`, `estimate_heartbeat.py`, `resolve_task_quality_plan.py` and `_stack_lifecycle_registry.py` read the bullets with patterns of their own. They were tried with `(delete)` and need no change.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `0689f829`; an earlier task may have moved them, the symbol names stay):
  - `skills/dev-implementation/resources/scripts/check_task_contract.py`: `check_amend` (`L449-L475`, `check_delete` goes after it), `_new_dir_base` (`L478-L482`), `_grounded_new_claims` (`L485-L544`), `check_allowed` (`L547-L603`), `_check_python_tier_b_allowed_coverage` (`L3007-L3092`), `_read_text_if_not_binary` (`L3104-L3111`), `check_surgical_anchors` (`L3281-L3311`), the new rule for Playwright specs before `L4787`, `check_task` (`L6271-L6426`).
  - `skills/dev-implementation/resources/scripts/task_contract.py`: `ALLOWED_BULLET` (`L43-L45`), `AllowedPath` (`L111-L116`), `parse_allowed_files` (`L243-L263`), `evaluate_done_gate` (`L1567-L1748`).
  - `skills/dev-implementation/resources/scripts/audit_epic.py`: `grader_text` (`L326-L346`).
- **Downstream Callers**: `check_epic_readiness.py`, `package_epic.py` and `lifecycle_runner.py` start the design check; `parse_allowed_files` is also read by `run_task_checks.py`, `dispatch_scope.py` and `audit_epic.py`. Suites: the ones in the rows V3 to V5. Suites that name a changed symbol: `skills/dev-implementation/resources/scripts/test_compute_execution_order.py`, `skills/dev-implementation/resources/scripts/test_replay_and_measure.py`, `skills/dev-implementation/resources/scripts/test_run_task_checks.py`, `tests/test_phase2a_validator_parity.py`, `tests/test_rpcph_e2e_acceptance_integration.py`, `tests/test_task_contract_ergonomics_e2e.py`, `tests/test_tpdr_revise_links_and_readiness_integration.py`, `tests/test_v142_task_contract_and_dispatch.py`, `tests/test_vint_amend_and_test_lock_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: GPR-HP-04, GPR-EC-04, GPR-ST-04, GPR-AR-04, GPR-FR-04, GPR-FR-10, GPR-FR-13

```gherkin
Scenario: [GPR-HP-04] [Tier C - Integration] a Playwright spec that a row repeats three times passes the design check
Given a repository with the wrapper, a task that changes "tests/e2e/a.spec.ts", which imports "@playwright/test", and seven variants of its row: GREEN with "playwright test tests/e2e/a.spec.ts --repeat-each=3", GREEN with the same command behind "npx --no-install", behind "npm --prefix apps/web exec --" and, as "node node_modules/@playwright/test/cli.js test", through "node", TIER-C with the same command and "--repeat-each 3", GREEN with "python3 scripts/run_web_e2e.py --cwd . --test-cmd npx --no-install playwright test tests/e2e/a.spec.ts --repeat-each=3", and GREEN with "playwright test --repeat-each=3" without a file
When "check_task_contract.py --design" checks each variant
Then no output contains "that no GREEN or TIER-C row repeats"

Scenario: [GPR-EC-04] [Tier C - Integration] a new package grounds its own files and nothing else does
Given a repository with the folders "crates/core" and "src", and four "Allowed files" lists of new files: "crates/api/Cargo.toml" with "crates/api/src/http/routes/users.rs"; "crates/api/src/http/routes/users.rs" alone; "src/new.py" with "src/x/y/z.py"; and "new.py" with "x/y/z/w.py"
When "check_task_contract.py --design" checks each list
Then the first list has no finding about a missing directory, and the other three have "crates/api/src/http/routes/users.rs (new) has no parent or grandparent directory", "src/x/y/z.py (new) has no parent or grandparent directory" and "x/y/z/w.py (new) has no parent or grandparent directory"

Scenario: [GPR-ST-04] [Tier C - Integration] a task that promises to delete a file is done only when the file is gone
Given the demo task with the additional bullet "`src/old.py` (delete)" and the committed file "src/old.py"
When "verify" and "status" run with the file in place, the file is deleted, "verify" runs again, the Definition of Done is ticked and "status" runs
Then the first "status" prints "condition 10: (delete) path still exists: src/old.py", and the second prints "done gate: PASS"

Scenario: [GPR-AR-04] [Tier C - Integration] the repeat rule covers Playwright specs of new designs only
Given a task that changes "src/a.test.ts", which imports "vitest"; a task whose only spec is "`tests/e2e/a.spec.ts` (delete) (amend) — replaced"; and a task that changes a Playwright spec and has no repeating row
When "check_task_contract.py --design" checks the first two, and the third is checked without "--design" and with "--design --allow-existing-done-new"
Then no output contains "that no GREEN or TIER-C row repeats"

Scenario: [GPR-FR-04] [Tier C - Integration] a Playwright spec that is not repeated three times is refused
Given a repository with the wrapper and five tasks: a spec that imports "@playwright/test" with a GREEN row without the option; the same with "--repeat-each=2"; the same whose only "--repeat-each=3" stands in a REGRESSION row; a spec that imports "test" from "./fixtures", which imports "@playwright/test"; and a new spec beside an existing Playwright spec, run by "python3 scripts/run_web_e2e.py --cwd . --test-cmd npx --no-install playwright test"
When "check_task_contract.py --design" checks each task
Then each output contains the path of the spec and " is a Playwright spec that no GREEN or TIER-C row repeats; add --repeat-each=3 to a row that runs it"

Scenario: [GPR-FR-10] [Tier C - Integration] a (delete) bullet that names no single existing file is refused
Given a repository with "src/b.py" and four tasks with the bullets "`src/a.py` (delete) (new)", "`src/*.py` (delete)", "`src` (delete)" and "`src/gone.py` (delete)"
When "check_task_contract.py --design" checks each task
Then the outputs contain "(delete) cannot be combined with (new): src/a.py", "(delete) requires an exact path: src/*.py", "(delete) requires an exact path: src" and "(delete) path does not exist: src/gone.py"

Scenario: [GPR-FR-13] [Tier C - Integration] a command that does not run Playwright on the spec repeats nothing
Given a repository with the wrapper and a script "scripts/smoke.py" without the option "--test-cmd", a task that changes "tests/e2e/a.spec.ts", which imports "@playwright/test", and thirteen variants of its GREEN row, each with "--repeat-each=3" and, unless it says otherwise, the words "playwright test tests/e2e/a.spec.ts" at its end: behind "echo"; behind "python3 scripts/smoke.py --label"; behind "python3 scripts/smoke.py --test-cmd"; behind "python3 -c 'print(1)'"; behind "bash -c 'echo 1'"; behind "npm run"; behind "npm --userconfig"; behind "npm exec" without "--"; behind "npx -c 'echo 1'"; "npx --no-install vitest run tests/e2e/a.spec.ts"; the wrapper without "--test-cmd"; the wrapper with "playwright test tests/e2e/other.spec.ts" behind "--test-cmd"; and "npx --no-install playwright test tests/e2e/a.spec.ts --list"
When "check_task_contract.py --design" checks each variant
Then each output contains "tests/e2e/a.spec.ts is a Playwright spec that no GREEN or TIER-C row repeats; add --repeat-each=3 to a row that runs it"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gpr_task_checks_integration.py::test_gpr_fr_04_a_playwright_spec_that_is_not_repeated_is_refused` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gpr_task_checks_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_check_task_contract.py skills/dev-implementation/resources/scripts/test_run_task_checks.py skills/dev-implementation/resources/scripts/test_sync_task_status.py tests/test_tpdr_done_gate_and_scope_integration.py tests/test_tpdr_provenance_and_c2_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rpcph_design_gates_and_rust_grammar_integration.py tests/test_rpcph_parser_and_cli_flags_integration.py tests/test_plq_end_to_end_acceptance.py tests/test_plq_task_contract_polyglot.py tests/test_lfwh_task_review_policy_integration.py tests/test_v142_task_contract_and_dispatch.py tests/test_vint_amend_and_test_lock_integration.py tests/test_task_contract_ergonomics_e2e.py tests/test_slqr_task_and_plan_contracts.py tests/test_dtf_scope_integration.py skills/dev-implementation/resources/scripts/test_compute_execution_order.py skills/dev-implementation/resources/scripts/test_replay_and_measure.py tests/test_phase2a_validator_parity.py tests/test_vlh_host_gate_and_contract_warn_integration.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_audit_epic.py skills/dev-implementation/resources/scripts/test_check_epic_readiness.py tests/test_dtrp_audit_critic_integration.py tests/test_rpcph_e2e_acceptance_integration.py tests/test_tpdr_revise_links_and_readiness_integration.py tests/test_gpr_evidence_rules_integration.py` | exit 0; contains "passed" | — |
| V6 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/check_task_contract.py skills/dev-implementation/resources/scripts/task_contract.py skills/dev-implementation/resources/scripts/audit_epic.py tests/test_gpr_task_checks_integration.py && ruff format --check skills/dev-implementation/resources/scripts/check_task_contract.py skills/dev-implementation/resources/scripts/task_contract.py skills/dev-implementation/resources/scripts/audit_epic.py tests/test_gpr_task_checks_integration.py && mypy skills/dev-implementation/resources/scripts/check_task_contract.py skills/dev-implementation/resources/scripts/task_contract.py skills/dev-implementation/resources/scripts/audit_epic.py tests/test_gpr_task_checks_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V7 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gpr-task-04.xml tests/test_gpr_task_checks_integration.py` | exit 0; results build/test-results/gpr-task-04.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`(delete)` in `task_contract.py`)**: `ALLOWED_BULLET` takes `(delete)` as a further marker beside `(new)` and `(amend)`, in any order and before the reason. `AllowedPath` gains `delete: bool = False` as its last field, and `parse_allowed_files` fills it. `grader_text` of `audit_epic.py` prints ` (delete)` after ` (new)`, so a changed marker shows up in the audit.
- **New contract (condition 10 of `evaluate_done_gate`)**: `condition 10: (delete) path still exists: <path>` for each `(delete)` entry whose path exists in the checkout of the task. It is reported beside the other conditions.
- **New contract (`check_delete(check, stem, entries, planned)`)**: runs with `--design`, for a task that is not `done` and without `--allow-existing-done-new`. Findings under `<stem>:Files`: `(delete) cannot be combined with (new): <path>`; `(delete) requires an exact path: <path>` for a glob or a folder; `(delete) path does not exist: <path>` when the file is neither on disk nor created by another task of the epic. A pre-existing test needs `(amend)` with a reason beside `(delete)`; the existing rule for `(amend)` does not change (`[SE-07]`).
- **Source (`check_allowed`, `_check_python_tier_b_allowed_coverage`, `check_surgical_anchors`, `check_task`)**: a `(delete)` entry is left out of the check that a listed path exists, of the expected files of the `TIER-B` row (also in the list that `TierBContractAdapter.validate_tier_b` gets), and of the anchor rule.
- **Source (`_grounded_new_claims`)**: when a claim is grounded and `_new_dir_base` returns `None`, the base is its parent folder if that folder does not exist on disk. A `(new)` file in an existing folder or in the repository root grounds nothing but itself. The rest of the function does not change, so two ungrounded files still cannot ground each other.
- **New contract (which path is a Playwright spec)**: the entry is no `(delete)`, holds no glob, matches `\.(?:spec|test)\.[cm]?[jt]sx?$`, and one of these holds: a `playwright test` command of any row names it; the file on disk imports `@playwright/test`, directly or through one relative import of a file of the project (suffixes none, `.ts`, `.tsx`, `.js`, `.mjs`); or the file is not on disk yet and a file with the same two suffixes in the same existing folder does.
- **New contract (when it counts as repeated)**: a command of a `GREEN` or `TIER-C` row counts when `_playwright_args` returns its arguments and the last `--repeat-each N` or `--repeat-each=N` among them is at least `MIN_REPEATS = 3`. The arguments that are no options and no option values are the filters (`_spec_filters(args)`); Playwright reads them as regular expressions on the path, with an optional `:line`. Without a filter the command covers every spec. Commands are split with `_split_sequential_subcommands` (`L2606-L2638`).
- **New contract (`_playwright_args(check: Checker, tokens: list[str]) -> list[str] | None`)**: the arguments behind `playwright test` when the command has an accepted form, else `None`. The words of the command are joined with NUL and matched from the start against one pattern, `PLAYWRIGHT_TEST`. An optional `env` and `NAME=value` words are removed before. The accepted forms are a closed list:
  1. `playwright test`. The word `playwright` can have a path before it and `@<version>` behind it.
  2. `npx`, then only `--no-install`, `--yes` or `-y`, then form 1.
  3. `npm exec --`, then form 1, with `--prefix <dir>` before or behind `exec` as the only option. The `--` is required, because npm takes `--repeat-each` for itself without it.
  4. `node <path>/@playwright/test/cli.js test`.
  5. The command that `_wrapped_command` returns, when it has one of the forms 1 to 4.
  Any other command gives `None`, also one with an option that the list does not name. Do not use `_unwrap_launcher_index` (`L1003`) here, because it skips options that it does not know. With `--list` among the arguments the result is `None` too, because Playwright then runs no test.
- **New contract (`_wrapped_command(check: Checker, command: str) -> str`)**: the words behind the first `--test-cmd`, joined in the same way. The script is the first word, or the second one when the first is an interpreter (`_interpreter_family`, `L992`). It is found with `_resolve_kit_script` (`L1718`) or below the root of the repository, and its text must contain `--test-cmd`. In every other case, also for `python3 -c`, the result is an empty string.
- **New contract (`PLAYWRIGHT_VALUE_FLAGS`)**: only these options of `playwright test` take the next word as their value: `-c`, `--config`, `-g`, `--grep`, `-gv`, `--grep-invert`, `-j`, `--workers`, `--browser`, `--global-timeout`, `--max-failures`, `--name`, `--output`, `--project`, `--repeat-each`, `--reporter`, `--retries`, `--shard`, `--timeout`, `--trace`, `--tsconfig`, `--ui-host`, `--ui-port`, `--update-source-method`. So the spec behind `--headed` is a filter.
- **New contract (finding, under `<stem>:Verification`)**: `<path> is a Playwright spec that no GREEN or TIER-C row repeats; add --repeat-each=3 to a row that runs it (accepted commands: verification-row-grammar.md)`. The check `check_playwright_repeats(check, stem, entries, rows)` runs in the design branch of `check_task`, after `check_full_verify_sh_rows` (`L4787-L4803`), and not with `--allow-existing-done-new`.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_gpr_hp_04_...`) and in its docstring (`[GPR-HP-04] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario are parametrised or run in a loop inside it. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`). The row V1 names `GPR-FR-04`, because `GPR-HP-04` also passes without the new rule. `GPR-ST-04` ticks the Definition of Done only after the second `verify`; an earlier tick changes the graded text of the task.

## Definition of Done

- [x] A spec without three repeats is refused in all five cases with the exact text (V2) — exit 0, 11 passed
- [x] The option counts in both forms, in each of the five accepted command forms, and without a file filter (V2) — exit 0, 11 passed
- [x] The thirteen commands of `GPR-FR-13` do not count (V2) — exit 0, 11 passed
- [x] A Vitest file, a deleted spec, a check without `--design` and an epic past Gate 2 give no finding (V2) — exit 0, 11 passed
- [x] The files of a new package are grounded by its manifest, and the other three lists are refused (V2) — exit 0, 11 passed
- [x] The done gate names a `(delete)` file that still exists and passes after its removal (V2) — exit 0, 11 passed
- [x] The four malformed `(delete)` bullets are refused with the exact text (V2) — exit 0, 11 passed
- [x] The suites of the callers pass (V3, V4, V5) — exit 0, V3 V4 V5 suites passed
- [x] The static checks pass on the files of this task (V6) — exit 0, ruff check, ruff format and mypy clean
- [x] The seven assigned scenarios pass with a fresh JUnit report at `build/test-results/gpr-task-04.xml` (V7) — exit 0, build/test-results/gpr-task-04.xml written

## Dependencies & Blockers

- Blocked by: [Task 02](../../epic/gate_parity_round2/task_02_evidence_rules.md)

## References & Rollback

- Reference HLD: [gate_parity_round2.md](../../epic/gate_parity_round2/gate_parity_round2.md)
- Reference BDD: [bdd_scenarios.md](../../epic/gate_parity_round2/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.
