---
id: "task_08_resume_note_and_receipt_reuse"
status: "done"
priority: "high"
assignee: null
epic: "dispatch_truthfulness"
dueDate: null
created: "2026-12-24T09:00:00Z"
modified: "2026-12-24T15:34:53Z"
completedAt: "2026-12-24T15:34:53Z"
labels: ["feature", "architecture"]
order: "a08"
review_tier: "full"
---

# Task 08: Resume Note and Receipt Reuse

Epic: [dispatch_truthfulness](../../epic/dispatch_truthfulness/dispatch_truthfulness.md)

## Requirement Analysis

After a quota limit the next profile gets the same prompt and repeats every step, also those that have passed (Unit 4 of the spec, observation `#2455`):

1. **A resume note**: the prompt of the next attempt says when the earlier attempt ran, where its output is, and that results recorded since then for the current commit count.
2. **`--reuse-receipt-since <time>`** on the quality runner: ends at once with the recorded pass, only when the receipt fits in every part. In any other case the run goes ahead.
3. **No normal brief names the option**, so a new verifier still starts from nothing.

This task gets `review_tier: "full"`, because a receipt that is reused wrongly would let an unverified commit pass Gate 4.

## Files

Allowed files:
- `scripts/agy_dispatch.py`
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `tests/test_dtf_receipt_reuse_integration.py` (new)

Read-only context:
- `.devtool/epic/dispatch_truthfulness/dispatch_truthfulness.md`
- `.devtool/epic/dispatch_truthfulness/bdd_scenarios.md`
- `.devtool/epic/dispatch_truthfulness/2026-12-24-dispatch-truthfulness-design.md`
- `tests/test_vlh_rebind_critic_metadata_integration.py`
- `tests/test_vint_gate4_binding_integration.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The dispatcher rotates only when the git snapshot is unchanged, so the note can say that no tracked file changed.
- The test for reuse repeats the checks of `mark_gate4_complete_on_receipt` and adds the age and the profile. It reads the receipt and never writes it.
- Only a quota rotation gets the note. A profile that does not offer the model did no work.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `2bdb4ccb`; an earlier task may have moved them, the symbol names stay):
  - `scripts/agy_dispatch.py`: `run_on_pool` (`L2434-L2783`; the prompt `L2461-L2465`, the end of the loop `L2778-L2783`).
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py`: `mark_gate4_complete_on_receipt` (`L1622-L1725`, the checks to repeat), `resolve_default_base_ref` (`L1315`), `_read_receipt` (`L3699`), `main` (`L4415-L4700`, option group `L4488-L4506`).
- **Downstream Callers**: `scripts/dev_config.py` and the runner call `run_on_pool`; the Gate 4 verifier and the quality skill start the quality runner. Suites: `tests/test_fpg_agy_dispatch.py`, `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py`, `tests/test_pwd_dispatch_wave.py`, `tests/test_lte_headless_flags.py`, `tests/test_v142_task_contract_and_dispatch.py`, `tests/test_urc_dev_config_cli.py`, `tests/test_awso_subprocess_env_isolation.py`, `tests/test_dwpc_clean_tree_and_headless_env.py`, `tests/test_fpg_set_provider_model_profile.py`, `tests/test_lte_token_report.py`, `tests/test_phase2b_cli_and_stage4.py`, `tests/test_phase3_watchdog_se12_and_c7.py`, `tests/test_vlh_rebind_critic_metadata_integration.py`, `tests/test_vint_gate4_binding_integration.py`, `tests/test_vint_e2e_acceptance.py`, `tests/test_gfhs_fast_path_and_runner.py`, `tests/test_g4t_pre_review_gate.py`, `tests/test_v142_review_contracts_and_title.py`, `tests/test_qgcch_polyglot_runner_integration.py`, `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: DTF-HP-08, DTF-EC-08, DTF-ST-08, DTF-AR-08, DTF-FR-08

```gherkin
Scenario: [DTF-HP-08] [Tier C - Integration] the profile that takes over is told what the earlier attempt did
Given a pool with the profiles "prof_a" and "prof_b", the brief "Verify the epic.", and a launcher that returns a quota error for the first call and "Done." for the second
When "agy_dispatch.run_on_pool" runs in write mode
Then the first prompt is the brief; the second starts with "RESUME NOTE", contains the start and end time of the first attempt, the path of the log file and "--reuse-receipt-since" followed by that start time, and ends with the brief; and the result has "status" equal to "ok" and "attempts" equal to 2

Scenario: [DTF-EC-08] [Tier C - Integration] a receipt is reused only when every part of it matches
Given a clean checkout with a receipt that says "PASS" for the profile "epic", HEAD, the base "main" and the code tree, and one change at a time: a time after the receipt, the status "FAIL", the profile "pr", another commit, another base commit, another code tree, an uncommitted file, and no receipt
When "verify_polyglot_registry.receipt_reuse_failure" runs with the receipt as it is and with each change
Then it returns None for the receipt as it is, and for the changes "receipt_older_than_requested", "receipt_status_not_pass", "receipt_profile_mismatch", "receipt_sha_mismatch", "base_binding_mismatch", "code_tree_sha_mismatch", "dirty_working_tree" and "missing_receipt" in this order

Scenario: [DTF-ST-08] [Tier C - Integration] a reused receipt ends the run at once and is left as it was
Given a registry with one provider whose command appends a line to "calls.txt", and one passing run with the profile "epic"
When "verify_polyglot_registry.py --profile epic --base-ref main --compact --reuse-receipt-since <time before the run>" runs, and then again with a time after the run
Then the first command exits 0, prints "GATE_PASS: reused receipt of <first 12 characters of HEAD>", adds no line to "calls.txt" and leaves the receipt file with the same bytes; the second prints "receipt not reused: receipt_older_than_requested" on stderr, adds a line to "calls.txt" and exits 0

Scenario: [DTF-AR-08] [Tier C - Integration] only a write attempt after a quota limit gets the note
Given a launcher that stores each prompt, and four runs: a single successful attempt, a read-only run with a quota rotation, a write run whose first profile does not offer the model, and a write run with two quota rotations
When "agy_dispatch.run_on_pool" runs for each, and "resume_context.py --emit-prompt brief --brief-role gate4-verifier" prints its brief
Then no prompt of the first three runs and no line of the brief contains "RESUME NOTE" or "--reuse-receipt-since", and the third prompt of the fourth run contains "RESUME NOTE" once and the start time of the first attempt

Scenario: [DTF-FR-08] [Tier C - Integration] a time that cannot be read is refused before anything runs
Given the registry of DTF-ST-08 and its passing receipt
When "verify_polyglot_registry.py --reuse-receipt-since yesterday" runs, and "--reuse-receipt-since 2026-12-24T10:00:00+00:00 --plan" runs
Then both exit 2, stderr contains "expects an ISO 8601 time with an offset" in the first case and "not allowed with" in the second, "calls.txt" has no new line, and the receipt file is unchanged
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtf_receipt_reuse_integration.py::test_dtf_hp_08_next_profile_is_told_what_the_earlier_attempt_did` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtf_receipt_reuse_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_agy_dispatch.py tests/test_dspf_dispatch_supervision_and_telemetry_integration.py tests/test_pwd_dispatch_wave.py tests/test_lte_headless_flags.py tests/test_v142_task_contract_and_dispatch.py tests/test_urc_dev_config_cli.py tests/test_awso_subprocess_env_isolation.py tests/test_dwpc_clean_tree_and_headless_env.py tests/test_fpg_set_provider_model_profile.py tests/test_lte_token_report.py tests/test_phase2b_cli_and_stage4.py tests/test_phase3_watchdog_se12_and_c7.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vlh_rebind_critic_metadata_integration.py tests/test_vint_gate4_binding_integration.py tests/test_vint_e2e_acceptance.py tests/test_gfhs_fast_path_and_runner.py tests/test_g4t_pre_review_gate.py tests/test_v142_review_contracts_and_title.py tests/test_qgcch_polyglot_runner_integration.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V6 | TIER-B | `ruff check scripts/agy_dispatch.py skills/quality_check/resources/scripts/verify_polyglot_registry.py tests/test_dtf_receipt_reuse_integration.py && ruff format --check skills/quality_check/resources/scripts/verify_polyglot_registry.py tests/test_dtf_receipt_reuse_integration.py && mypy scripts/agy_dispatch.py skills/quality_check/resources/scripts/verify_polyglot_registry.py tests/test_dtf_receipt_reuse_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V7 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dtf-task-08.xml tests/test_dtf_receipt_reuse_integration.py` | exit 0; results build/test-results/dtf-task-08.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`agy_dispatch.py:2778-2783`)**: in the `else` branch that records a quota rotation, when `mode == "write"` and `exec_intervals` is not empty, `prompt_text = _resume_note(exec_intervals, log_path) + "\n\n" + brief`, where `brief` is the prompt as it was before the loop. The note is therefore replaced, never stacked.
- **New contract (`agy_dispatch._resume_note(intervals, log_path) -> str`)**: one paragraph that starts with `RESUME NOTE:`. It names the start of the first interval and the end of the last, says that the attempt stopped at a quota limit and changed no tracked file, and names the log file. It says that results recorded since the start for the current commit count, that every step without such a result must run, and that the quality runner takes `--reuse-receipt-since <start>`. The times are the ISO 8601 texts of `exec_intervals`, unchanged. No profile name is in it.
- **New contract (`verify_polyglot_registry.receipt_reuse_failure(repo_root: Path, *, profile: str, base_ref: str, since: datetime, sha: str = "") -> str | None`)**: `None` when the receipt can be reused, else the first code that applies, in this order: `missing_receipt` (absent, unreadable or not an object), `receipt_status_not_pass`, `receipt_older_than_requested` (the receipt stores `timestamp` as epoch seconds; the code applies when it is missing or not a number, or when `float(timestamp) < since.timestamp()`), `receipt_profile_mismatch`, `receipt_sha_mismatch` (against `HEAD`, and against `sha` when given), `dirty_working_tree` (after `_maybe_restore_ide_title_noise`, with `_check_clean_working_tree`), `base_binding_mismatch` (`base_sha` and `merge_base_sha` from `_resolve_base_and_merge_base`; also when the base cannot be resolved), `code_tree_sha_mismatch`. It writes nothing.
- **New contract (`main`)**: `--reuse-receipt-since` (metavar `TIME`) in `mode_group`, so it cannot be combined with `--plan`, `--results`, `--mark-gate4-complete` or `--rebind-if-code-unchanged`. Its `type` function accepts an ISO 8601 time with an offset (a final `Z` counts as `+00:00`, because Python 3.9 does not read it) and otherwise raises `argparse.ArgumentTypeError("expects an ISO 8601 time with an offset")`, which exits `2`.
- **Source (`verify_polyglot_registry.py:4550-4552`)**: directly after the registry is read and before anything runs, the base is `--base-ref`, else `resolve_default_base_ref(repo_root, data, None)`. When `receipt_reuse_failure` returns `None`, the runner prints `GATE_PASS: reused receipt of <first 12 characters>` with `--compact`, else a JSON object with `status` `"PASS"`, `reused_receipt` `true`, `profile` and `repository_sha`, and returns `0`. Otherwise it writes `receipt not reused: <code>` to stderr and goes on with the normal run.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_dtf_hp_0N_...`) and in its docstring (`[DTF-HP-0N]`), and each scenario id is on exactly one test function. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path` with `monkeypatch`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`). The provider of `DTF-ST-08` is a script in the temporary repository that appends a line to a git-ignored `calls.txt`. `DTF-EC-08` changes one part of the receipt or of the repository at a time and restores it.

## Definition of Done

- [x] The prompt after a quota rotation starts with the note and ends with the brief; it names the start time, the log and the option (V2) — exit 0, 5 passed (DTF-HP-08: first prompt is the brief, second starts with RESUME NOTE and ends with the brief; DTF-AR-08: third prompt after two rotations holds it once)
- [x] No other attempt, and no brief of `resume_context.py`, holds the note or the option (V2) — exit 0, 5 passed (DTF-AR-08: single, read-only, not-offered runs and every line of the gate4-verifier brief are free of the note and the option)
- [x] A receipt is reused only when status, age, profile, commit, tree state, base and code tree fit; each mismatch has its code (V2) — exit 0, 5 passed (DTF-EC-08: None, then the eight codes in order)
- [x] A reused receipt keeps its bytes and starts no provider; a refused one leads to a normal run (V2) — exit 0, 5 passed (DTF-ST-08: calls.txt 1 line and same receipt bytes after the reuse, 2 lines after the refusal)
- [x] A time without an offset is refused with exit code `2` before anything runs (V2) — exit 0, 5 passed (DTF-FR-08: yesterday, no offset and --plan each exit 2, calls.txt and receipt unchanged)
- [x] The suites of the callers pass (V3, V4, V5) — exit 0 (V3 283 passed, V4 135 passed, V5 39 passed)
- [x] The static checks pass on the files of this task (V6) — exit 0 (ruff check, ruff format --check, mypy: no issues in 3 source files)
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/dtf-task-08.xml` (V7) — exit 0, 5 passed; build/test-results/dtf-task-08.xml written at 22:19

## Dependencies & Blockers

- Blocked by: [Task 06](../../epic/dispatch_truthfulness/task_06_allowed_files_check.md)

## References & Rollback

- Reference HLD: [dispatch_truthfulness.md](../../epic/dispatch_truthfulness/dispatch_truthfulness.md)
- Reference BDD: [bdd_scenarios.md](../../epic/dispatch_truthfulness/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.
