---
id: "task_09_review_runner"
status: "done"
priority: "high"
assignee: null
epic: "reviewer_isolation"
dueDate: null
created: "2026-12-25T00:00:00Z"
modified: "2026-12-25T21:10:51Z"
completedAt: "2026-12-25T21:10:51Z"
labels: ["feature", "security"]
order: "a09"
review_tier: "full"
---

# Task 09: Reviews Run Without Secrets and in the Sandbox

Epic: [reviewer_isolation](../../epic/reviewer_isolation/reviewer_isolation.md)

## Requirement Analysis

The review runner copies the caches and secret files of the project into the review copy, runs the checks of the epic there and starts the reviewer in the same folder (Units 1 and 2 of the spec).

1. **Strip**: after the checks and before the first reviewer, the listed secret files leave the copy. This holds for all four providers. When one cannot be removed, no reviewer starts.
2. **Sandbox**: Kiro and Claude start under the rules of Task 07, with the review copy as the only project folder that they may write.
3. **Skip**: when the sandbox cannot start, the next provider is asked, and the reason is in the record.
4. **Record**: two new lines say how the reviewer was limited, and what was removed and not searched.
5. **Fresh copy**: when a sandboxed reviewer ended without a verdict, the next one gets a new copy (`[SE-20]`).

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `skills/dev-implementation/resources/scripts/proof_workspace.py`
- `tests/rvi_support.py`
- `tests/test_rvi_review_run_integration.py` (new)
- `skills/dev-implementation/resources/scripts/test_run_external_review.py` (amend) — the stub reviewers write their evidence files into the cache folder of their CLI, where the sandbox lets them write
- `tests/test_g4t_pre_review_gate.py` (amend) — the same reason
- `tests/test_erif_scope_and_revision_integration.py` (amend) — the same reason
- `tests/test_erif_runner_isolation_and_preflight_integration.py` (amend) — the same reason; the stub that changes a document outside its copy is now Codex, which the sandbox does not cover

Read-only context:
- `.devtool/epic/reviewer_isolation/reviewer_isolation.md`
- `.devtool/epic/reviewer_isolation/bdd_scenarios.md`
- `.devtool/epic/reviewer_isolation/2026-12-25-reviewer-isolation-design.md`
- `scripts/reviewer_sandbox.py` (new)
- `scripts/reviewer_sandbox.sb` (new)
- `scripts/_worktree_usage.py` (new)
- `scripts/agy_quota.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The checks of the epic need the secret files, for example to build the app. The strip therefore comes after them.
- The strip runs after the checks and again on every new copy.
- A sandboxed reviewer may write to its copy. What it leaves in a cache or in another file that git ignores shows no change, and `git clean` keeps it. The next reviewer, who may be Antigravity without this sandbox, would run it with the commands of the project. The copy is therefore replaced and not cleaned. The new one has the same path, because the prompt and the record hold this path.
- Only a folder with the marker of a review copy is opened for writing. Another folder, such as the main checkout, stays closed.
- The sandbox wraps `execute` in `_execute_candidate`, the only place that starts a provider without a profile. Antigravity starts through its own launcher and stays outside (decision D2).
- A test that says "the reviewer was not started" by a missing file must write this file where the sandbox allows it. Otherwise it would pass for the wrong reason. The folder `.kiro/` must not be used for this, because it switches the quota check of Kiro on.
- The record names counts and names of cache folders. It never holds the name of a secret file (`[SE-15]`).
- An old record without the two lines stays valid, because `check` does not ask for them.
- The rules rest on `LCD-1`. A CLI that fails under them ends with an error, and the runner takes the next candidate.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `a731ab5a`; an earlier task may have moved them, the symbol names stay):
  - `skills/dev-implementation/resources/scripts/run_external_review.py`: `_start_problem` (Task 06, behind `L207`) and a new loader before it; `_execute_candidate` (`L4754-L4890`, the call of `execute`); a new function (`L5586`); `_run_with_candidate_exhaustion` (`L5866-L6775`, one parameter) and `_populate_verdict_meta` in it (`L6101-L6129`); `run` (`L7628-L8133`, behind `_call_collect_facts` and in the call of `_run_with_candidate_exhaustion`).
  - `skills/dev-implementation/resources/scripts/proof_workspace.py`: `review_worktree` (its lines from `worktree add` to `_seed_caches`) and a new function before it.
  - `skills/dev-implementation/resources/scripts/test_run_external_review.py`: `ReviewCase` (`L88-L204`) and the four tests with a counter file (`L909-L1059`).
  - `tests/test_g4t_pre_review_gate.py`: `_review` (`L139-L177`).
  - `tests/test_erif_scope_and_revision_integration.py`: the three tests that capture a prompt (`L394-L567`).
  - `tests/test_erif_runner_isolation_and_preflight_integration.py`: `test_principal_doc_maps_repo_local_absolute_path_and_snapshots_external_doc` (`L1862-L2004`).
- **Downstream Callers**: `review_worktree` is called by `run_external_review.py` only; `proof_workspace.py` is also used by `prove_epic_tests.py`. `_execute_candidate` is called three times in this file and once in an acceptance suite, there with the provider `agy`. `run` is the command line. Suites that start a stub reviewer: the ones in the rows V3 to V6. Suites that run the changed code: `skills/dev-implementation/resources/scripts/test_run_external_review.py`, `skills/dev-implementation/resources/scripts/test_local_review.py`, `tests/test_g4t_pre_review_gate.py`, `tests/test_erif_scope_and_revision_integration.py`, `tests/test_erif_runner_isolation_and_preflight_integration.py`, `tests/test_urc_external_review_integration.py`, `tests/test_gpr_end_to_end_integration.py`, `tests/test_gpr_pre_review_receipt_integration.py`, `tests/test_gpr_review_fixes_integration.py`, `tests/test_gpr_runner_order_integration.py`, `tests/test_dtf_external_review_refusal_integration.py`, `tests/test_mrtr_e2e_acceptance.py`, `tests/test_tto_external_review.py`, `tests/test_dtrp_critic_run_integration.py`, `tests/test_phase1a_review_and_streaming.py`, `tests/test_rpe_review_exhaustion.py`, `tests/test_erif_e2e_acceptance_integration.py`, `tests/test_aeh_review_record_and_acceptance_integration.py`, `tests/test_dtf_reviewer_asked_again_integration.py`, `tests/test_tdpt_review_worktree_and_sdd_plans_integration.py`, `tests/test_rvi_provider_ready_integration.py`, `tests/test_erif_worktree_and_bookkeeping_integration.py`, `tests/test_rvi_review_copy_integration.py`, `tests/test_vint_proof_workspace_integration.py`, `tests/test_dspf_argv_tree_and_worktree_gc_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: RVI-HP-09, RVI-EC-12, RVI-ST-11, RVI-AR-10, RVI-FR-12, RVI-FR-13

```gherkin
Scenario: [RVI-HP-09] [Tier C - Integration] the checks see the secret files and the reviewer does not
Given an epic whose "Integration results:" command writes the names that it finds of "secureFiles/key.jks" and "local.properties" to a file outside the copy, a main checkout with both files, and a stub reviewer for each of the four providers that lists the files of its working folder
When "run_external_review.py run --epic-dir demo --base main" runs once for each provider
Then the command has found both files each time, no list of a reviewer contains one of them, each run records a verdict, and the main checkout still holds both files

Scenario: [RVI-EC-12] [Tier C - Integration] the record names the places that the strip did not search
Given an epic whose "Integration results:" command copies "secureFiles/key.jks" to "target/copied.jks.txt", and a main checkout with that key and the cache "target"
When a review runs with a stub reviewer
Then the line "- **Secrets**:" of the record is "1 removed by name; not searched: target, files and output of the checks", and neither the name "key.jks" nor its content stands in the record

Scenario: [RVI-ST-11] [Tier C - Integration] the record tells how each reviewer was limited
Given a stub reviewer for each of the four providers, "ANTHROPIC_API_KEY" set for the run of Claude, and an old record without the two lines
When a principal review, which copies no caches, runs with each provider, and "run_external_review.py check" reads the old record
Then the line "- **Sandbox**:" is "sandbox-exec" for Kiro, "sandbox-exec; open: login keychain, ANTHROPIC_API_KEY" for Claude and "provider limits" for Codex and Antigravity; the line "- **Secrets**:" is "none copied" in all four records; and the check gives the same result for the old record as before

Scenario: [RVI-AR-10] [Tier C - Integration] the review runner puts every run of Kiro and Claude into the sandbox
Given a stub reviewer for each of the four providers that tries to write to the main checkout, and a principal review and a code review for each
When the eight reviews run
Then the main checkout has the files of the Codex and Antigravity stubs only, and all eight reviews record a verdict

Scenario: [RVI-FR-12] [Tier C - Integration] no reviewer starts while a secret file is still in the copy
Given a main checkout with "secureFiles/key.jks", and a check that takes the write permission of the folder "secureFiles" in the review copy away
When a review runs with a stub reviewer that writes a file when it starts
Then the runner exits 2, prints "Secret files" and "a listed file could not be removed from the review copy" without the name "key.jks", the file of the reviewer does not exist, no round is recorded, and the review copy is gone

Scenario: [RVI-FR-13] [Tier C - Integration] the next provider is asked when the sandbox is not available
Given the provider order "kiro", "claude", "codex", a host whose sandbox cannot start, and a stub reviewer for each
When "run_external_review.py run --auto-quota" runs, and then again with the order "kiro", "claude"
Then the first review is recorded for Codex and lists "kiro/default: SKIPPED (sandbox unavailable" and "claude/default: SKIPPED (sandbox unavailable" as skipped, the second exits 3, and the stubs of Kiro and Claude have not started
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rvi_review_run_integration.py::test_rvi_hp_09_the_checks_see_the_secret_files_and_the_reviewer_does_not` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rvi_review_run_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_run_external_review.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_local_review.py tests/test_g4t_pre_review_gate.py tests/test_erif_scope_and_revision_integration.py tests/test_erif_runner_isolation_and_preflight_integration.py tests/test_urc_external_review_integration.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gpr_end_to_end_integration.py tests/test_gpr_pre_review_receipt_integration.py tests/test_gpr_review_fixes_integration.py tests/test_gpr_runner_order_integration.py tests/test_dtf_external_review_refusal_integration.py` | exit 0; contains "passed" | — |
| V6 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mrtr_e2e_acceptance.py tests/test_tto_external_review.py tests/test_dtrp_critic_run_integration.py tests/test_phase1a_review_and_streaming.py tests/test_rpe_review_exhaustion.py tests/test_erif_e2e_acceptance_integration.py tests/test_aeh_review_record_and_acceptance_integration.py tests/test_dtf_reviewer_asked_again_integration.py tests/test_tdpt_review_worktree_and_sdd_plans_integration.py tests/test_rvi_provider_ready_integration.py` | exit 0; contains "passed" | — |
| V9 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_erif_worktree_and_bookkeeping_integration.py tests/test_rvi_review_copy_integration.py tests/test_vint_proof_workspace_integration.py tests/test_dspf_argv_tree_and_worktree_gc_integration.py` | exit 0; contains "passed" | — |
| V7 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/run_external_review.py skills/dev-implementation/resources/scripts/proof_workspace.py skills/dev-implementation/resources/scripts/test_run_external_review.py tests/rvi_support.py tests/test_rvi_review_run_integration.py tests/test_g4t_pre_review_gate.py tests/test_erif_scope_and_revision_integration.py tests/test_erif_runner_isolation_and_preflight_integration.py && ruff format --check skills/dev-implementation/resources/scripts/proof_workspace.py skills/dev-implementation/resources/scripts/test_run_external_review.py tests/rvi_support.py tests/test_rvi_review_run_integration.py tests/test_g4t_pre_review_gate.py tests/test_erif_scope_and_revision_integration.py tests/test_erif_runner_isolation_and_preflight_integration.py && mypy --ignore-missing-imports --follow-imports=silent skills/dev-implementation/resources/scripts/run_external_review.py skills/dev-implementation/resources/scripts/proof_workspace.py skills/dev-implementation/resources/scripts/test_run_external_review.py tests/rvi_support.py tests/test_rvi_review_run_integration.py tests/test_g4t_pre_review_gate.py tests/test_erif_scope_and_revision_integration.py tests/test_erif_runner_isolation_and_preflight_integration.py` | exit 0 | — |
| V8 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/rvi-task-09.xml tests/test_rvi_review_run_integration.py` | exit 0; results build/test-results/rvi-task-09.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`_load_reviewer_sandbox() -> Any`)**: loads `reviewer_sandbox.py` beside `_PERSONA_CONFIG_PATH` once and keeps it in `sys.modules["reviewer_sandbox"]`, so that a test which changes the module changes the one that the runner uses.
- **New contract (`_start_problem`)**: `None` for a provider outside `COVERED` and for a set `_launcher_override`; else the answer of `unavailable_reason()`; else, for `claude`, the reason of Task 06.
- **New contract (`_execute_candidate`)**: for a provider in `COVERED` it calls `execute` inside `box.sandboxed(cmd, child_env, copy=<copy>)` with the command and the environment that this yields; other providers get `cmd` and `child_env` unchanged. `<copy>` is `root` when it holds the file `proof_workspace.REVIEW_WORKTREE_MARKER`, else `None`. `SandboxUnavailable` returns `127, "", <text>, None`.
- **Source (`run_external_review.py:1318`)**: `_find_runaway_nested_pids` ends a reviewer whose parent process also names `kiro-cli chat` or `claude -p` in its command line. `sandbox-exec` becomes the reviewer and keeps the process id, so the command that `sandboxed` yields is safe. The runner never starts a reviewer through the command line of `reviewer_sandbox.py`, which stays the parent; a trial on 2026-12-25 that did so lost its reviewer to signal 9 after a few seconds.
- **Source (`run_external_review.py:2155`)**: `execute(..., env=...)` already takes an environment.
- **New contract (`run`)**: right behind the checks (`_call_collect_facts`) it calls `remove_secrets(snap_root)`. `OSError` and `subprocess.CalledProcessError` print the gate banner with the title `Secret files` and the text `a listed file could not be removed from the review copy: <type of the error>`, and the runner returns `2`. No name of a file is printed. The number goes to `_run_with_candidate_exhaustion` as the keyword `removed_secrets: int | None = None`; it is `None` for a review that copies no caches.
- **New contract (`renew_review_worktree(source_wt: Path, path: Path, sha: str, *, seed_caches: bool) -> None`, in `proof_workspace.py`)**: removes the copy `path` with `_worktree_usage.remove_review_copy` and raises `ProofBlocked("the used review copy could not be removed")` when it stays; then `git worktree prune`, and the same steps as `review_worktree`: `worktree add --detach`, the exclude entry, the marker, and the caches when `seed_caches` is set. Both functions share these steps through one private function.
- **New contract (fresh copy, in `_run_with_candidate_exhaustion`)**: when a provider in `COVERED` was started in a review copy and gave no verdict, the copy is renewed before the next provider or profile starts, right before `status_lines` takes the state `before`. `seed_caches` is `removed_secrets is not None`; in this case `remove_secrets` runs on the new copy and its answer replaces `removed_secrets`. `OSError` and `subprocess.CalledProcessError` become `ProofBlocked("no fresh copy for the next reviewer: <type of the error>")`. `run` already turns `ProofBlocked` into the line `error: detached review worktree blocked: <reason>` and exit `2`. A run without a further candidate makes no new copy.
- **New contract (test of the fresh copy)**: `test_the_next_reviewer_gets_a_fresh_copy` carries no scenario id, because the scenarios are fixed. The order is `kiro`, `codex` with `--auto-quota`, and the main checkout has `secureFiles/key.jks` and the cache `target` with one file. First case: the stub `kiro-cli` changes a tracked file, writes a new ignored file, changes the file in `target` and adds one there; the stub `codex` then finds the tracked state, the original file in `target`, neither of the new files and no `key.jks`, and the record says `1 removed by name`. Second case: the stub `kiro-cli` changes a tracked file and protects the file in `target` with `/usr/bin/chflags uchg`; the runner exits `2` with `the used review copy could not be removed`, and `codex` has not started. The test takes the protection away in a `finally` block.
- **New contract (`_secrets_note(removed, cache_mounts) -> str`)**: `none copied` for `None`; else `<n> removed by name; not searched: <places>`. The places are the names of the copied cache folders in alphabetical order, without those that `is_secret_name` knows, followed by `files and output of the checks`, all joined with `, `.
- **New contract (record)**: behind `Family` the metadata of a verdict gets `Sandbox`, the answer of `record(provider, os.environ)`, and `Secrets`, the answer of `_secrets_note`. They are written as `- **Sandbox**: <text>` and `- **Secrets**: <text>`.
- **New contract (changed tests)**: the evidence files of a stub `claude` lie in `Library/Caches/claude-cli-nodejs/` of the temporary home, and those of a stub `kiro-cli` in `Library/Caches/kiro-cli/`. `ReviewCase` gets `use_state_folder(name)`, which sets `stdin`, `args` and `counter` and the variables `FAKE_STDIN` and `FAKE_ARGS`; `install(name)` calls it. No assertion of these tests changes.
- **New contract (`tests/rvi_support.py`)**: the helpers for a review: a repository with the epic `demo` that the runner accepts, `review(...)`, which runs the command line with a stub for one provider, and `record(...)`, which reads the last round. They follow `ReviewCase` in `test_run_external_review.py`.
- **New contract (`RVI-HP-09`, `RVI-EC-12`)**: secret files and caches lie in the worktree in which the review is started, because the copy is filled from there. A stub that prints its file list must not write into its working folder, since the runner refuses a verdict when the reviewer changed the working tree.
- **New contract (`RVI-FR-12`)**: the check runs `chmod a-w secureFiles`. The removal of the copy at the end gives the permission back (Task 04).
- **New contract (tests)**: Except for the test of the fresh copy, each test function carries its scenario id in its name (`test_rvi_hp_09_...`) and in its docstring (`[RVI-HP-09] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario are parametrised or run in a loop inside it. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`).

## Definition of Done

- [x] The checks see both secret files, and no reviewer of the four providers does (V2) — V2 exit 0, 7 passed (RVI-HP-09: 4 providers)
- [x] The record names the number of removed files and the places that were not searched, and no secret name (V2) — V2 exit 0 (RVI-EC-12: `1 removed by name; not searched: target, files and output of the checks`)
- [x] The line `Sandbox` is right for all four providers, and an old record stays valid (V2) — V2 exit 0 (RVI-ST-11: 4 records, `check` equal with and without the two lines)
- [x] Kiro and Claude cannot write to the main checkout in either kind of review (V2) — V2 exit 0 (RVI-AR-10: 8 reviews, only codex and agy files)
- [x] No reviewer starts while a listed file is still in the copy, and the copy is removed (V2) — V2 exit 0 (RVI-FR-12: exit 2, no round, no copy, 4 providers)
- [x] The reviewer after a sandboxed one gets a fresh copy without the secret files, and does not start when the used copy cannot be removed (V2) — V2 exit 0 (`test_the_next_reviewer_gets_a_fresh_copy`, both cases)
- [x] Without a sandbox the next provider is asked; without another one the runner exits `3` (V2) — V2 exit 0 (RVI-FR-13)
- [x] The suites of the review runner and of the review copy pass, and the ones that prove "not started" write where the sandbox allows it (V3, V4, V5, V6, V9) — V3 74 passed, V4 96 passed, V5 46 passed, V6 151 passed, V9 65 passed, all exit 0
- [x] The static checks pass on the files of this task (V7) — V7 exit 0 (ruff check, ruff format --check, mypy)
- [x] The six assigned scenarios pass with a fresh JUnit report at `build/test-results/rvi-task-09.xml` (V8) — V8 exit 0, report written

## Dependencies & Blockers

- Blocked by: [Task 06](../../epic/reviewer_isolation/task_06_provider_ready.md)
- Blocked by: [Task 07](../../epic/reviewer_isolation/task_07_sandbox.md)

## References & Rollback

- Reference HLD: [reviewer_isolation.md](../../epic/reviewer_isolation/reviewer_isolation.md)
- Reference BDD: [bdd_scenarios.md](../../epic/reviewer_isolation/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.
