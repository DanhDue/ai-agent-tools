---
id: "task_04_downstream_tests"
status: "done"
priority: "high"
assignee: null
epic: "claim_evidence_rules"
dueDate: null
created: "2026-12-27T00:00:00Z"
modified: "2026-12-27T15:26:53Z"
completedAt: "2026-12-27T15:26:53Z"
labels: ["feature", "bugfix", "architecture"]
order: "a04"
review_tier: "full"
---

# Task 04: Downstream Tests Come from Git, and an Epic Gate Says What It Left Out

Epic: [claim_evidence_rules](../../epic/claim_evidence_rules/claim_evidence_rules.md)

## Requirement Analysis

The step `downstream_tests` looks for the tests of a changed Python module by walking through the folders. It also finds files that git ignores, such as an old copy of the repository, and then judges them (Unit 8 of the spec, observation 2512). It runs only in the profile `pr`, and no other profile says that it was left out (2596).

1. **Candidates from git**: tracked files, and new files that git does not ignore.
2. **One note**: every other profile makes the same search without running a test, and prints one line when files remain that no pytest command of the profile names.
3. **A project can answer**: the new manifest field `test_suite_capabilities` names the capabilities that run the tests through a script. Then the note disappears, and `pr` no longer runs these tests twice.

This task carries doubt LCD-3: the kit takes the word of the project for it that the script runs these tests. It also changes the protected file `.agents/quality/python-quality.json`, which it lists for this reason.

## Files

Allowed files:
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `skills/python-quality-check/resources/scripts/validate_python_quality.py`
- `skills/python-quality-check/resources/schemas/python-quality.schema.json`
- `skills/python-quality-check/references/python-capability-contract.md`
- `skills/quality_check/references/provider-registry-contract.md`
- `.agents/quality/python-quality.json`
- `tests/test_cer_downstream_tests_integration.py` (new)

Read-only context:
- `.devtool/epic/claim_evidence_rules/claim_evidence_rules.md`
- `.devtool/epic/claim_evidence_rules/bdd_scenarios.md`
- `.devtool/epic/claim_evidence_rules/2026-12-27-claim-evidence-rules-design.md`
- `skills/quality_check/resources/scripts/_provider_manifest_common.py`
- `skills/quality_check/resources/scripts/aggregate_quality_results.py`
- `scripts/verify.sh`
- `tests/test_gmt_gate_logs_integration.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The kit cannot see which files a script runs. For one merge it would name 109 files here and 172 in another repository that their scripts do run. So the project says it, once.
- The note is no verdict. It changes neither the status nor the exit code of the gate.
- The search costs one to three seconds. It runs after the checks of the provider.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run` and no `<profile>-cli` alias.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `acf7203a`; an earlier task may have moved them, the symbol names stay):
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py`: `discover_downstream_test_targets` (`L2370-L2491`) with the walk (`L2422-L2430`), `_pytest_command_uncovered_targets` (`L2541-L2614`), the block `profile == "pr"` (`L3882-L4045`), the provider result with `"warnings": validator_warnings` (`L4101`), `format_compact_output` (`L4712-L4827`); new `_downstream_candidates`, new `_downstream_note`
  - `skills/python-quality-check/resources/scripts/validate_python_quality.py`: `validate_python_config` (`L31-L200`), after the loop over the capabilities
  - `skills/python-quality-check/resources/schemas/python-quality.schema.json`: a new property behind the list of heavy capabilities (`L38-L45`)
- **Downstream Callers**: `discover_downstream_test_targets` and `format_compact_output` are called in the same file. Suites: `tests/test_tpdr_resolver_and_prereview_integration.py`, `tests/test_gfhs_end_to_end_acceptance.py`, `tests/test_gfhs_semaphore_and_estimator.py`, `tests/test_plq_quality_contracts_and_scaffolder.py`, `tests/test_qgcch_cache_and_contract_provenance_integration.py`, `tests/test_slqr_registry_and_schemas.py`, `tests/test_ohk_docs_and_acceptance.py`, `skills/python-quality-check/resources/scripts/test_validate_python_quality.py`, `skills/setup_quality_check/resources/scripts/test_scaffold_quality_manifest.py`, and the readers of the compact output: `tests/test_polyglot_gate4.py`, `tests/test_rsdh_heartbeat_quality.py`, `tests/test_web_quality_integration.py`, `tests/test_qgcch_polyglot_runner_integration.py`, `tests/test_trc_worker_pool_triage.py`, `tests/test_tpdr_provenance_and_c2_integration.py`, `tests/test_gate_step_events.py`, `tests/test_g4t_fail_fast_and_web_steps.py`, `tests/test_gmt_gate_logs_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: CER-HP-05, CER-HP-06, CER-EC-03, CER-EC-04, CER-FR-02, CER-FR-03

```gherkin
Scenario: [CER-HP-05] [Tier C - Integration] a test file that git ignores is no downstream test
Given a repository with the changed module "src/app/store.py", the tracked test "tests/test_store.py", a new test "tests/test_new_store.py" that is not added yet, and the ignored copy "old_copy/tests/test_store.py"
When "discover_downstream_test_targets" looks for the tests of the module
Then it returns "tests/test_new_store.py" and "tests/test_store.py" and nothing else

Scenario: [CER-HP-06] [Tier C - Integration] an epic gate says once which tests it did not run
Given a Python repository whose profile "epic" runs its tests through "bash run_tests.sh", and a changed module that four test files import
When the gate runs with "--profile epic --execute --compact" and with "--json"
Then the compact output has exactly one line that starts with "GATE_NOTE: ", and it names "downstream_tests is not part of profile epic", "4 test files", the first three files and "and 1 more" and "test_suite_capabilities", the JSON result holds the same sentence among the warnings of the provider, and verdict and exit code are the ones without the note

Scenario: [CER-EC-03] [Tier C - Integration] no note when there is nothing to say
Given the Python repository of the epic gate, once with a change in "README.md" only, once with a visible command "python3 -m pytest" in the profile "epic", and once in the profile "pr"
When the gate runs with "--compact"
Then no run prints "GATE_NOTE:", and the run with the profile "pr" has the step "downstream_tests" as before

Scenario: [CER-EC-04] [Tier C - Integration] a project names the capability that runs its tests
Given the Python repository of the epic gate with "test_suite_capabilities" set to "test", and with a profile "scheduled" that does not run "test"
When the gate runs with the profiles "epic", "pr" and "scheduled"
Then "epic" prints no note, "pr" has no step "downstream_tests", and "scheduled" prints a note without the sentence about "test_suite_capabilities"

Scenario: [CER-FR-02] [Tier C - Integration] a wrong name in the new manifest field is refused
Given a Python manifest with the capability "test" and the field "test_suite_capabilities", once with the value "tests", once with a text in place of a list, and once with "test" twice
When "validate_python_quality.py" checks it
Then each check has the status "BLOCKED" with the code "invalid_test_suite_capabilities", the first message names "tests" and the capabilities that exist, and a manifest with "test" passes

Scenario: [CER-FR-03] [Tier C - Integration] the gate goes on when the search for tests fails
Given the Python repository of the epic gate, and a search for downstream tests that raises "OSError"
When the gate runs with the profile "epic"
Then it ends with the verdict of its own checks and prints no "GATE_NOTE:"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_cer_downstream_tests_integration.py::test_cer_hp_05_a_test_file_that_git_ignores_is_no_downstream_test` | exit 1; contains "AssertionError" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_cer_downstream_tests_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/python-quality-check/resources/scripts/test_validate_python_quality.py skills/setup_quality_check/resources/scripts/test_scaffold_quality_manifest.py tests/test_tpdr_resolver_and_prereview_integration.py tests/test_gfhs_end_to_end_acceptance.py tests/test_gfhs_semaphore_and_estimator.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_plq_quality_contracts_and_scaffolder.py tests/test_qgcch_cache_and_contract_provenance_integration.py tests/test_slqr_registry_and_schemas.py tests/test_polyglot_gate4.py tests/test_rsdh_heartbeat_quality.py tests/test_web_quality_integration.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_qgcch_polyglot_runner_integration.py tests/test_trc_worker_pool_triage.py tests/test_tpdr_provenance_and_c2_integration.py tests/test_gate_step_events.py tests/test_g4t_fail_fast_and_web_steps.py tests/test_gmt_gate_logs_integration.py` | exit 0; contains "passed" | — |
| V6 | REGRESSION | `env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short --maxfail=3 tests/test_ohk_docs_and_acceptance.py` | exit 0; contains "passed" | — |
| V7 | REGRESSION | `python3 skills/doc_quality_check/resources/scripts/check_document.py skills/python-quality-check/references/python-capability-contract.md skills/quality_check/references/provider-registry-contract.md` | exit 0 | — |
| V8 | TIER-B | `ruff check skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/python-quality-check/resources/scripts/validate_python_quality.py tests/test_cer_downstream_tests_integration.py && ruff format --check skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/python-quality-check/resources/scripts/validate_python_quality.py tests/test_cer_downstream_tests_integration.py && mypy --ignore-missing-imports --follow-imports=silent skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/python-quality-check/resources/scripts/validate_python_quality.py tests/test_cer_downstream_tests_integration.py` | exit 0 | — |
| V9 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/cer-task-04.xml tests/test_cer_downstream_tests_integration.py` | exit 0; results build/test-results/cer-task-04.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path other than `.agents/quality/python-quality.json`.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`_downstream_candidates(root: Path) -> list[str]`)**: in a git repository the output of `git ls-files -z --cached --others --exclude-standard`, started in the root, without double entries, without a file that is missing on the disk, and without a path that has a part in `_DOWNSTREAM_IGNORED_DIRS`; sorted. When git is missing or fails, or outside of a repository, the walk of today. `discover_downstream_test_targets` takes its candidates from it and keeps its name rule and its three ways to match.
- **New contract (`_pytest_command_uncovered_targets(..., suite_capabilities: Sequence[str] = ())`)**: returns an empty list when a name of `suite_capabilities` is among `caps_to_run`. The block of the profile `pr` and the note both pass the field of the manifest.
- **New contract (the note)**: for a Python provider (the same test as in the block of `pr`), for each profile except `pr`, when the run was not stopped. The text is `downstream_tests is not part of profile <profile>. <n> test files import or name a changed module, and no pytest command of this profile names them: <first three> and <k> more.` For one file it is `1 test file imports or names a changed module, and no pytest command of this profile names it: <file>.` The sentence ` If a script of the project runs them, list its capability in test_suite_capabilities.` follows only when the manifest does not have the field. The text goes into the `warnings` of the provider.
- **New contract (`format_compact_output`)**: a warning of a provider that starts with `downstream_tests is not part of profile ` becomes the line `GATE_NOTE: <provider>:<text>` after the lines of its checks. Other warnings are not printed, as today.
- **New contract (errors)**: an exception in the search or in the note is caught, and the gate goes on without the note. In the profile `pr` an error keeps its behaviour of today.
- **New contract (`validate_python_config`)**: the optional field `test_suite_capabilities` is a list without double entries, and each entry is a key of `capabilities`. Otherwise one finding with the code `invalid_test_suite_capabilities`; the message names the wrong value and the capabilities that exist. The field belongs to Python only, so the common checks of all stacks do not change.
- **New contract (documents)**: `python-capability-contract.md` gets rule 9 with the name of the field, an example, and this sentence: the kit cannot check which tests a script really runs, so a wrong entry hides a gap in `pr` too. `provider-registry-contract.md` names the line `GATE_NOTE` and the field in its list of shared keys, as a key of the Python manifest.
- **New contract (`.agents/quality/python-quality.json`)**: `"test_suite_capabilities": ["test"]` as a new line below the heavy capabilities. `CER-FR-02` also checks this file with the validator. `scripts/verify.sh` names every test file of the repository, and `tests/test_g4t_verify_flags.py` guards that.
- **Source (`tests/test_tpdr_resolver_and_prereview_integration.py:845-867`)**: its small repository has its files tracked or not ignored, so it should pass without a change. When it does not, the worker stops and reports.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_cer_hp_05_...`) and in its docstring (`[CER-HP-05] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario run in a loop inside it. Each `assert` that proves the scenario has a message, so that a failure prints `AssertionError`. The module under test is imported inside the test function or a fixture, never at the top of the test file. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, asks a server or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. Mail addresses in tests use the reserved domains only.

## Definition of Done

- [x] A file that git ignores is no candidate, a new file that is not added yet is one (V2) — V2 exit 0, 6 passed; `test_cer_hp_05` returns the tracked and the new test, not `old_copy/`
- [x] An epic gate prints one note with the number, three names and the rest (V2) — V2 exit 0, 6 passed; `test_cer_hp_06` sees one `GATE_NOTE:` line and the same text in the JSON `warnings`
- [x] With the field the note is gone and `pr` runs no `downstream_tests` step (V2) — V2 exit 0, 6 passed; `test_cer_ec_04` sees no note in `epic`, only `test` in `pr`
- [x] A wrong value of the field is refused with the names that exist (V2) — V2 exit 0, 6 passed; `test_cer_fr_02` sees one `invalid_test_suite_capabilities` finding for each of 3 wrong values
- [x] A failing search does not change the gate (V2) — V2 exit 0, 6 passed; `test_cer_fr_03` ends with `GATE_VERDICT: PASS` and no `GATE_NOTE:`
- [x] The manifest of this repository has the field and passes the validator (V2) — V2 exit 0, 6 passed; `validate_python_quality.py` exit 0 for `pr` and `epic`
- [x] The documents describe the field and its limit (V7) — V7 exit 0, 2 documents, 0 findings
- [x] The suites that read the gate output or the manifests pass without a change (V3, V4, V5, V6) — V3, V4, V5, V6 exit 0; no existing test file changed
- [x] Each new test of a RED row failed on the code before the change, for the reason that the task describes (V1) — V1 exit 1, `AssertionError`: the old walk also returned `old_copy/tests/test_store.py`
- [x] The static checks pass on the files of this task (V8) — V8 exit 0: ruff check, ruff format --check, mypy on 3 files
- [x] The 6 assigned scenarios pass with a fresh JUnit report at `build/test-results/cer-task-04.xml` (V9) — V9 exit 0, 6 tests, 0 failures in the report

## Dependencies & Blockers

- Blocked by: [Task 02](../../epic/claim_evidence_rules/task_02_old_text_runs.md)

## References & Rollback

- Reference HLD: [claim_evidence_rules.md](../../epic/claim_evidence_rules/claim_evidence_rules.md)
- Reference BDD: [bdd_scenarios.md](../../epic/claim_evidence_rules/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its functions; no data migration is needed.
