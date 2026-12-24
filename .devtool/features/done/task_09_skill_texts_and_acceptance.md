---
id: "task_09_skill_texts_and_acceptance"
status: "done"
priority: "medium"
assignee: null
epic: "dispatch_truthfulness"
dueDate: null
created: "2026-12-24T09:00:00Z"
modified: "2026-12-24T16:34:59Z"
completedAt: "2026-12-24T16:34:59Z"
labels: ["feature", "docs"]
order: "a09"
review_tier: "full"
---

# Task 09: Skill Texts, Registration and Acceptance

Epic: [dispatch_truthfulness](../../epic/dispatch_truthfulness/dispatch_truthfulness.md)

## Requirement Analysis

The orchestrator acts on the skill texts, so the new results help only when the texts say what to do with them:

1. **Texts**: the wave line, the new statuses with the reaction to each, `--require-json` in the dispatch commands of roles whose brief demands JSON, `--allowed`, saved work, and the new variables.
2. **Registration**: the nine new suites in `scripts/verify.sh`, section `64`.
3. **Change log**: the section `Unreleased` names every change.
4. **Acceptance**: three workers of one wave with three different results, a lost worker whose work reaches the next one, and a takeover that is still checked.

This task gets `review_tier: "full"`, because `scripts/verify.sh` and the skill texts are load-bearing for every release.

## Files

Allowed files:
- `skills/dev-implementation/SKILL.md`
- `skills/dev-implementation/references/worker-execution-rules.md`
- `skills/dev-config/SKILL.md`
- `skills/dev-lifecycle/references/orchestration-roles.md`
- `skills/cross-model-review/SKILL.md`
- `scripts/resume_context.py`
- `scripts/verify.sh`
- `CHANGELOG.md`
- `tests/test_dtf_end_to_end_integration.py` (new)

Read-only context:
- `.devtool/epic/dispatch_truthfulness/dispatch_truthfulness.md`
- `.devtool/epic/dispatch_truthfulness/bdd_scenarios.md`
- `.devtool/epic/dispatch_truthfulness/2026-12-24-dispatch-truthfulness-design.md`
- `scripts/dev_config.py`
- `scripts/agy_dispatch.py`
- `skills/dev-implementation/resources/scripts/manage_worker_pool.py`
- `tests/test_g4t_verify_flags.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- `skills/dev-implementation/SKILL.md` holds 4285 words, and `tests/test_erif_e2e_acceptance_integration.py` holds it to 4470. The full rules go to `references/worker-execution-rules.md`; the skill gets one sentence for each. The limit is not raised.
- The acceptance tests use the commands as an orchestrator does. They replace no function of the kit.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `2bdb4ccb`; an earlier task may have moved them, the symbol names stay):
  - `skills/dev-implementation/SKILL.md`: the dispatch paragraph (`L138`) and wave setup (`L144-L145`).
  - `skills/dev-implementation/references/worker-execution-rules.md`: the pool recovery list (`L70-L75`).
  - `skills/dev-config/SKILL.md`: the `dispatch` and `dispatch-wave` rows (`L50-L53`) and the exit code paragraph (`L54`).
  - `skills/dev-lifecycle/references/orchestration-roles.md`: the dispatch command and exit codes (`L37-L45`).
  - `skills/cross-model-review/SKILL.md`: the reviewer walk (`L60-L73`) and the fixer dispatch (`L91`).
  - `scripts/resume_context.py`: the dispatch commands of the modes `implement` (`L4065`), `cross-review` (`L4075`) and `finish` (`L4085`).
  - `scripts/verify.sh`: the suite list (`L912-L917`).
  - `CHANGELOG.md`: `## Unreleased`.
- **Downstream Callers**: the prompts of `resume_context.py` start Stage 3 sessions; `scripts/verify.sh` runs before each release. Suites: `tests/test_g4t_verify_flags.py`, `tests/test_vint_reports_and_briefs_integration.py`, `tests/test_fpg_acceptance.py`, `tests/test_assistant_orchestrator_handoff.py`, `tests/test_fpg_governance_text.py`, `tests/test_trc_reviewer_briefs_and_governance.py`, `tests/test_dtrp_docs_contract_integration.py`, `tests/test_erif_e2e_acceptance_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: DTF-HP-09, DTF-EC-09, DTF-ST-09, DTF-AR-09, DTF-FR-09

```gherkin
Scenario: [DTF-HP-09] [Tier C - Integration] one wave shows a finished, an empty and an out-of-scope worker as three different results
Given an epic with three tasks, a wave file with three slots, and a stub "claude" that by its prompt either writes an allowed file and prints a JSON summary, prints nothing, or writes a file outside the list and prints a JSON summary
When "dev_config.py dispatch-wave --mode write --require-json --epic demo_epic --wave 1" runs
Then the command exits 1, stderr holds one line per slot with "status=ok", "status=no_output" and "status=scope_violation", and the "results" of the JSON on stdout name the same three statuses in the order of the slots

Scenario: [DTF-EC-09] [Tier C - Integration] the skill texts state the new rules within their limits
Given the files "skills/dev-implementation/SKILL.md", "skills/dev-implementation/references/worker-execution-rules.md", "skills/dev-config/SKILL.md", "skills/dev-lifecycle/references/orchestration-roles.md" and "skills/cross-model-review/SKILL.md", and the prompts that "resume_context.py --emit-prompt" prints for the modes "implement", "cross-review" and "finish"
When the test reads them
Then the first holds at most 4470 words and names "[dispatch-wave] slot=" and "--require-json"; the second names "refs/d3nexus/saved/", "git merge --squash" and "scope_violation"; the third names "no_output", "no_summary", "scope_violation", "--allowed", "D3NEXUS_DISK_SLOT_GB" and "D3NEXUS_WORKER_DIR"; the fourth names "no_output" and "scope_violation"; the fifth names "permission_denied_plan_mode"; each prompt names "--require-json", the first also "--task <task_id> --slot <n>", and the second also "--allowed <glob>"

Scenario: [DTF-ST-09] [Tier C - Integration] a lost worker's work is saved and handed to the next worker
Given a dispatch in slot 1 for "task_02_x" whose stub wrote "half.txt" and sleeps, and whose dispatch process the test ended with SIGKILL
When "manage_worker_pool.py sync --slot 1 --task task_02_x --status working --force-reset" runs, then "resume_context.py" prints the brief of the task, and then a second dispatch runs in the slot with a stub that prints "Done."
Then the first command ends the stub and prints a "saved:" line, the brief names that ref, "git show <ref>:half.txt" prints the content of the file, and the second dispatch exits 0 with "status" equal to "ok"

Scenario: [DTF-AR-09] [Tier C - Integration] the new suites are registered and the change log names every change
Given "scripts/verify.sh" and "CHANGELOG.md" of the repository
When the test reads the suite list and the section "Unreleased"
Then the list holds every tracked file "tests/test_dtf_*.py" once with the section "64", and the section names "no_output", "scope_violation", "--reuse-receipt-since", "refs/d3nexus/saved/", "D3NEXUS_DISK_SLOT_GB" and "permission_denied_plan_mode"

Scenario: [DTF-FR-09] [Tier C - Integration] a takeover after a quota limit is still checked against the list
Given a pool with two profiles, the allowed file "src/a.py", and a launcher that returns a quota error for the first call and writes "src/b.py" and prints "Done." for the second
When "agy_dispatch.run_on_pool" runs in write mode for the task
Then the result has "attempts" equal to 2, "status" equal to "scope_violation", exit code 1 and a report that contains "outside Allowed files: src/b.py", the second prompt starts with "RESUME NOTE", no profile holds a lease, and the workers folder is empty
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtf_end_to_end_integration.py::test_dtf_ec_09_skill_texts_state_the_new_rules_within_their_limits` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtf_end_to_end_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_verify_flags.py tests/test_vint_reports_and_briefs_integration.py tests/test_fpg_acceptance.py tests/test_assistant_orchestrator_handoff.py tests/test_fpg_governance_text.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_dtrp_docs_contract_integration.py tests/test_erif_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtf_answers_integration.py tests/test_dtf_reviewer_asked_again_integration.py tests/test_dtf_worker_records_integration.py tests/test_dtf_saved_work_integration.py tests/test_dtf_scope_integration.py tests/test_dtf_wave_integration.py tests/test_dtf_receipt_reuse_integration.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff check scripts/resume_context.py tests/test_dtf_end_to_end_integration.py && ruff format --check scripts/resume_context.py tests/test_dtf_end_to_end_integration.py && mypy scripts/resume_context.py tests/test_dtf_end_to_end_integration.py --ignore-missing-imports --follow-imports=silent && bash -n scripts/verify.sh && python3 skills/doc_quality_check/resources/scripts/check_document.py CHANGELOG.md skills/dev-implementation/SKILL.md skills/dev-implementation/references/worker-execution-rules.md skills/dev-config/SKILL.md skills/dev-lifecycle/references/orchestration-roles.md skills/cross-model-review/SKILL.md` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dtf-task-09.xml tests/test_dtf_end_to_end_integration.py` | exit 0; results build/test-results/dtf-task-09.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (reaction to each result, in `worker-execution-rules.md`, linked from `skills/dev-implementation/SKILL.md`)**:
  - `no_output` of a read-only role (`task-reviewer`, `fix-planner`): dispatch that role once more with the same brief; never the implementer. A second one is a blocker.
  - `no_output` of a worker in write mode: inspect the slot; no automatic retry, because the worker may have changed files.
  - `no_summary`: read the report in the log and judge from it; do not run the worker again for the missing JSON alone.
  - `scope_violation`: the report names the paths and nothing is reverted. Decide for each path: undo it in the slot, or report the task as blocked so that Role 2.1 amends `Allowed files`.
  - `slot_busy` and `SLOT_BUSY`: another writer holds the checkout; wait for it, never remove the lock file. Waiting does not help when the caller itself runs inside that writer: a write worker that dispatches a second writer into its own checkout, or a runner started inside a write dispatch. Start it in another checkout.
  - `warning: kept worker record <pid>`: the kit could not read the start time of that process, so it ended nothing. Look at the process before the next write dispatch into that checkout.
  - Saved work: `sync --force-reset` saves under `refs/d3nexus/saved/` and `git merge --squash <ref>` brings it back. A saved ref also holds untracked files that are not ignored, which can include secrets: never push these refs, and never use `git push --mirror` in such a repository.
- **Source (`skills/dev-implementation/SKILL.md:138`, `:144-145`)**: the dispatch commands end with `--require-json`; one sentence says that a line `[dispatch-wave] slot=<n> ...` on stderr marks the end of a slot and that its review starts then, while the rule against finalizing or merging beside a working slot stays.
- **Source (`skills/dev-config/SKILL.md:50-54`)**: the rows name `--require-json` and `--allowed GLOB`; the exit code paragraph lists `no_output`, `no_summary` and `scope_violation` under `1` and names `D3NEXUS_DISK_SLOT_GB` (GiB for one slot, `0` turns the estimate off) and `D3NEXUS_WORKER_DIR`.
- **Source (`orchestration-roles.md:37-45`)**: the dispatch command ends with `--require-json`, and the text of exit code `1` names the three statuses and links the reaction list.
- **Source (`skills/cross-model-review/SKILL.md:60-73`, `:91`)**: one sentence: a refused agy reviewer is recorded as `permission_denied_plan_mode`, and under `--auto-quota` the next candidate runs. The fixer dispatch ends with `--require-json` and names `--allowed <glob>` for the files of the findings.
- **Source (`resume_context.py:4065`, `:4075`, `:4085`)**: ` --require-json` is appended to the dispatch and `dispatch-wave` commands of these three prompts, after `--epic ...` and, for the wave, after `--wave <k>`. The write command of `implement` also gets ` --task <task_id> --slot <n>` before it, with the words that a `gate4-verifier` runs without these two. Both write commands of `cross-review` (`review-fixer` and `apply-plan`) also get ` --allowed <glob>`, with the words that the option is repeated for each file of the findings or of the plan. Without them the scope check of `task_06` reports `not_checked` for each command that is copied from a prompt. No other text changes.
- **Source (`scripts/verify.sh:917`)**: nine tuples `("64", "pytest", "tests/test_dtf_<name>_integration.py", <priority weight>, <affects doc only>)` after the last tuple of section `63`. The last field is `True` only for `end_to_end`, which reads the skill texts. The suites that start real processes (`worker_records`, `wave`, `end_to_end`) run alone, because their paths are in `TIMING_SENSITIVE_SUITES`.
- **New contract (check before Gate 5, by Role 2.1 and not by the worker of this task)**: `_dispatch_answer.classify_answer(text, "")` runs, read-only, over every file under the projects folder of the host that starts with `dispatch-profile:` and holds `agy-exit=0`. `text` is the file without the `dispatch-profile:` line and the `agy-*` lines. Only counts are reported, for each CLI, and no text, path or profile name. Expected: each run that is `no_output` did no work. A run that finished its work with a blank answer is the stop condition of `LCD-1`. A log mixes stdout and stderr without a marker, so a run with a blank stdout and text on stderr counts as answered, and the number is a lower bound. Role 2.1 therefore also starts one short read-only dispatch for each CLI that has quota with the code of the epic branch, and expects `ok`. The Gate 5 text names both results and each CLI that could not be tried.
- **New contract (`CHANGELOG.md`)**: entries under `Added`, `Changed` and `Fixed` of `## Unreleased` in the style of the entries there. `After updating` says that a dispatch without an answer now exits `1`, and that a `Allowed files` list with a gap now shows at dispatch.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_dtf_hp_0N_...`) and in its docstring (`[DTF-HP-0N]`), and each scenario id is on exactly one test function. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path` with `monkeypatch`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`). `DTF-HP-09` and `DTF-ST-09` run the commands with `subprocess` in a temporary repository with an epic worktree and slots; the stub `claude` chooses its behaviour from a word in the prompt.

## Definition of Done

- [x] Each of the five skill files names the rules that `DTF-EC-09` lists, and `skills/dev-implementation/SKILL.md` holds at most 4470 words (V2) — exit 0, 5 passed; SKILL.md 4330 words
- [x] The three prompts of `resume_context.py` pass `--require-json`; the implementer's command names its task and slot, and both fixer commands name `--allowed` (V2) — exit 0, 5 passed
- [x] The nine suites are registered in section `64`, and the change log names every change (V2, V3) — exit 0, 5 passed; V3 203 passed
- [x] One wave reports `ok`, `no_output` and `scope_violation` for three workers (V2) — exit 0, 5 passed
- [x] The work of a lost worker is saved, named in the next brief and readable (V2) — exit 0, 5 passed
- [x] A takeover after a quota limit is checked against the list and leaves no lease and no record (V2) — exit 0, 5 passed
- [x] The suites of the callers pass (V3, V4) — exit 0; V3 203 passed, V4 52 passed
- [x] The static checks pass on the files of this task (V5) — exit 0; ruff, format, mypy, bash -n, check_document 0 findings
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/dtf-task-09.xml` (V6) — exit 0, 5 passed, 0 failures
- [ ] The answer rule was run over the dispatch logs of the host and in one live dispatch for each CLI with quota, and no run that finished its work is reported as `no_output` (Gate 5)

## Dependencies & Blockers

- Blocked by: [Task 02](../../epic/dispatch_truthfulness/task_02_external_review_refusal.md)
- Blocked by: [Task 03](../../epic/dispatch_truthfulness/task_03_runner_asks_the_reviewer_again.md)
- Blocked by: [Task 07](../../epic/dispatch_truthfulness/task_07_wave_start_and_end.md)
- Blocked by: [Task 08](../../epic/dispatch_truthfulness/task_08_resume_note_and_receipt_reuse.md)

## References & Rollback

- Reference HLD: [dispatch_truthfulness.md](../../epic/dispatch_truthfulness/dispatch_truthfulness.md)
- Reference BDD: [bdd_scenarios.md](../../epic/dispatch_truthfulness/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.
