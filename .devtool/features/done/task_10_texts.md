---
id: "task_10_texts"
status: "done"
priority: "high"
assignee: null
epic: "reviewer_isolation"
dueDate: null
created: "2026-12-25T00:00:00Z"
modified: "2026-12-25T21:29:48Z"
completedAt: "2026-12-25T21:29:48Z"
labels: ["docs", "contract"]
order: "a10"
review_tier: "full"
---

# Task 10: Texts and Reviewer Instructions

Epic: [reviewer_isolation](../../epic/reviewer_isolation/reviewer_isolation.md)

## Requirement Analysis

Agents follow the texts of the kit. Some of them now call a command that would stop, or give advice that would put foreign ledger rows into a commit. This task changes these places and adds the new commands and reasons where an agent needs them.

1. **Stage 4**: `archive-done` gets `--epic-dir <epic_dir>` in the three texts and in the brief of the `stage4-integrator`. The table of landing results describes the set-aside and `restore-ledgers`.
2. **Reviews**: both review skills name the reason `sandbox unavailable`. The two reviewer instructions explain what a refused command means.
3. **Configuration**: `kiro-sol`, `model not offered` and the printed read-only command.
4. **Cleanup**: the bucket `IN_USE_PROTECTED`, `--quiet-hours` and the new meaning of `check-quota --stop`.

## Files

Allowed files:
- `skills/finishing-a-development-branch/SKILL.md`
- `skills/dev-implementation/SKILL.md`
- `skills/dev-lifecycle/references/orchestration-roles.md`
- `scripts/resume_context.py`
- `skills/check-quota/SKILL.md`
- `skills/dev-config/SKILL.md`
- `docs/dev-config-quick-guide.en.md`
- `skills/cross-model-review/SKILL.md`
- `skills/principal-review/SKILL.md`
- `skills/quality_check/references/gate4-speed-guide.md`
- `skills/dev-implementation/references/external-review-prompt.md`
- `skills/principal-review/references/principal-review-prompt.md`
- `tests/test_rvi_texts_integration.py` (new)

Read-only context:
- `.devtool/epic/reviewer_isolation/reviewer_isolation.md`
- `.devtool/epic/reviewer_isolation/bdd_scenarios.md`
- `.devtool/epic/reviewer_isolation/2026-12-25-reviewer-isolation-design.md`
- `skills/dev-implementation/references/principal-review-prompt.md`
- `scripts/reviewer_sandbox.py` (new)
- `tests/rvi_support.py` (new)

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The texts have size limits. `skills/dev-implementation/SKILL.md` has 4412 of 4470 words and gets two. `skills/dev-lifecycle/SKILL.md` and `rules/CRITICAL_RULES.md` are full and do not change.
- `skills/dev-implementation/references/principal-review-prompt.md` only points to the real file and stays as it is.
- The sentence in the reviewer instructions does not name a provider, because the same file goes to all four.
- The new wording was tried on a copy of the kit, and the suites that read these texts passed with it.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `a731ab5a`; an earlier task may have moved them, the symbol names stay):
  - `skills/finishing-a-development-branch/SKILL.md`: the paragraph on Step 1 (`L50`), the archival hook (`L136`), the table of landing results (`L233`).
  - `skills/dev-implementation/SKILL.md`: the archival command of Phase 5 (`L324`).
  - `skills/dev-lifecycle/references/orchestration-roles.md`: the row `stage4-integrator` (`L64`).
  - `scripts/resume_context.py`: the brief of the `stage4-integrator` (`L3769`).
  - `skills/check-quota/SKILL.md`: the row `check-quota --stop` (`L41`).
  - `skills/dev-config/SKILL.md`: the list below the table of presets (`L95-L107`).
  - `docs/dev-config-quick-guide.en.md`: the list of efforts (`L106`).
  - `skills/cross-model-review/SKILL.md` (`L68`) and `skills/principal-review/SKILL.md` (`L67`): the sentence on runtime failures of a candidate.
  - `skills/quality_check/references/gate4-speed-guide.md`: the first case of a killed check (`L119-L120`).
  - `skills/dev-implementation/references/external-review-prompt.md` (`L56`) and `skills/principal-review/references/principal-review-prompt.md` (`L43`): the end of the section `Mandatory Dynamic Probing Rule`.
- **Downstream Callers**: agents and the review runner read these files. Suites that read them: the ones in the rows V3 to V5. Suites that run the changed code: `tests/test_tto_docs_and_slimming.py`, `tests/test_phase3_watchdog_se12_and_c7.py`, `tests/test_ohk_cmr_and_contracts.py`, `tests/test_dtrp_design_risk_consumers_integration.py`, `tests/test_dtrp_docs_contract_integration.py`, `tests/test_fpg_english_only_text.py`, `tests/test_fpg_governance_text.py`, `tests/test_lte_skill_mass.py`, `tests/test_ghc_docs_and_rules.py`, `tests/test_gpr_docs_contract_integration.py`, `tests/test_mrtr_docs_and_stage1_pointer_integration.py`, `tests/test_rpe_lifecycle_and_docs.py`, `tests/test_trc_reviewer_briefs_and_governance.py`, `scripts/test_resume_context.py`, `scripts/test_lifecycle_document_contract.py`, `tests/test_phase2b_cli_and_stage4.py`, `tests/test_phase2a_validator_parity.py`, `tests/test_phase1a_review_and_streaming.py`, `tests/test_tto_external_review.py`, `tests/test_cqra_external_review_proposed.py`, `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`, `tests/test_erif_e2e_acceptance_integration.py`, `tests/test_assistant_orchestrator_handoff.py`, `tests/test_lfwh_task_review_policy_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: RVI-HP-11, RVI-AR-11, RVI-FR-14

```gherkin
Scenario: [RVI-HP-11] [Tier C - Integration] the texts name the new commands and reasons where an agent needs them
Given the files "skills/finishing-a-development-branch/SKILL.md", "skills/dev-implementation/SKILL.md", "skills/dev-lifecycle/references/orchestration-roles.md", "skills/quality_check/references/gate4-speed-guide.md", "skills/cross-model-review/SKILL.md", "skills/principal-review/SKILL.md" and "skills/dev-config/SKILL.md"
When the test reads them
Then the first names "archive-done --epic-dir <epic_dir>" and "restore-ledgers"; the second and the third name "archive-done --epic-dir <epic_dir>"; the fourth names "IN_USE_PROTECTED" and "--quiet-hours"; the fifth and the sixth name "sandbox unavailable"; and the seventh names "kiro-sol" and "model not offered"

Scenario: [RVI-AR-11] [Tier C - Integration] the reviewer instructions explain the sandbox and the texts keep their limits
Given the two instruction files "skills/dev-implementation/references/external-review-prompt.md" and "skills/principal-review/references/principal-review-prompt.md", and the size limits of the kit
When the test reads and counts them
Then each of the two contains "Operation not permitted" and "is not a finding"; "skills/dev-implementation/SKILL.md" has at most 4470 words, "skills/dev-lifecycle/SKILL.md" at most 2495, and "rules/CRITICAL_RULES.md" at most 8192 bytes

Scenario: [RVI-FR-14] [Tier C - Integration] no text keeps an instruction that the epic made wrong
Given all tracked English texts below "skills/", "rules/" and "docs/", without reports, epics and plans
When the test searches them
Then none calls "archive-done" without "--epic-dir" or "--all", and none contains "merge/copy those rows onto the branch"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rvi_texts_integration.py::test_rvi_hp_11_the_texts_name_the_new_commands_and_reasons_where_an_agent_needs_them` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rvi_texts_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_tto_docs_and_slimming.py tests/test_phase3_watchdog_se12_and_c7.py tests/test_ohk_cmr_and_contracts.py tests/test_dtrp_design_risk_consumers_integration.py tests/test_dtrp_docs_contract_integration.py tests/test_fpg_english_only_text.py tests/test_fpg_governance_text.py tests/test_lte_skill_mass.py tests/test_ghc_docs_and_rules.py tests/test_gpr_docs_contract_integration.py tests/test_mrtr_docs_and_stage1_pointer_integration.py tests/test_rpe_lifecycle_and_docs.py tests/test_trc_reviewer_briefs_and_governance.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 scripts/test_resume_context.py scripts/test_lifecycle_document_contract.py tests/test_phase2b_cli_and_stage4.py tests/test_phase2a_validator_parity.py tests/test_phase1a_review_and_streaming.py tests/test_tto_external_review.py tests/test_cqra_external_review_proposed.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V6 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_erif_e2e_acceptance_integration.py tests/test_assistant_orchestrator_handoff.py tests/test_lfwh_task_review_policy_integration.py` | exit 0; contains "passed" | — |
| V7 | TIER-B | `ruff check scripts/resume_context.py tests/test_rvi_texts_integration.py && ruff format --check scripts/resume_context.py tests/test_rvi_texts_integration.py && mypy --ignore-missing-imports --follow-imports=silent scripts/resume_context.py tests/test_rvi_texts_integration.py && python3 skills/doc_quality_check/resources/scripts/check_document.py skills/finishing-a-development-branch/SKILL.md skills/dev-implementation/SKILL.md skills/dev-lifecycle/references/orchestration-roles.md skills/check-quota/SKILL.md skills/dev-config/SKILL.md docs/dev-config-quick-guide.en.md skills/cross-model-review/SKILL.md skills/principal-review/SKILL.md skills/quality_check/references/gate4-speed-guide.md skills/dev-implementation/references/external-review-prompt.md skills/principal-review/references/principal-review-prompt.md` | exit 0 | — |
| V8 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/rvi-task-10.xml tests/test_rvi_texts_integration.py` | exit 0; results build/test-results/rvi-task-10.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (finishing skill)**: the paragraph on Step 1 delegates `archive-done --epic-dir <epic_dir>`, and the hook runs `python3 "$SYNC_SCRIPT" archive-done --epic-dir <epic_dir>`. In the row `3`, dirty files collide with the merge, the sentence that starts with "If `land` warns that" becomes: "`land` sets added rows of `.devtool/*LEDGER.md` aside and puts them back itself. When it says that `the ledger rows cannot be set aside`, follow its message and never discard a row." The rest of the row stays. A new row follows it: "`3`, ledger rows of an earlier landing wait", "A landing was killed before it put the rows back", "Run `python3 "$INTEGRATE" restore-ledgers --base <base-branch>`, then land again. Do the same after a landing that warns `run restore-ledgers`".
- **New contract (other calls of `archive-done`)**: `skills/dev-implementation/SKILL.md`, the row `stage4-integrator` and the brief in `scripts/resume_context.py` say `archive-done --epic-dir <epic_dir>`.
- **New contract (`skills/check-quota/SKILL.md`)**: "Stop the Quota Dashboard web server that listens on the port; browsers and other programs keep running".
- **New contract (`skills/dev-config/SKILL.md`)**: two entries before the one on `agy` models with `claude` in their name: "Kiro alias `kiro-sol` (`gpt-5.6-sol`, efforts `low`/`medium`/`high`/`xhigh`): in the catalogue, in no preset. `quota-check` and the reviewer preflight ask Kiro for its models and refuse a bound model that the plan lacks with `model not offered: <id>`." and "`resolve --mode read-only --format argv` prints a Kiro command that starts through `scripts/reviewer_sandbox.py`, because Kiro has no read-only mode. Run it as printed." The quick guide adds `kiro-sol`: `low|medium|high|xhigh` to its list of efforts.
- **New contract (review skills)**: the sentence "Runtime quota, auth, disabled-account, or unentitled-model failures advance ..." starts with "Reviewers of `claude` and `kiro` run in the macOS sandbox, so a caller that is in a sandbox itself skips them with `sandbox unavailable: <cause>`; runtime quota, ..." in both files.
- **New contract (`gate4-speed-guide.md`)**: behind "cleanup guidance." of the first case: "`worktree-gc` keeps a worktree in the bucket `IN_USE_PROTECTED` while a process uses it and for 6 hours after its last commit; `--quiet-hours <n>` changes the second limit, and `0` turns it off."
- **New contract (both reviewer instructions)**: a new last paragraph of the section `Mandatory Dynamic Probing Rule`: "You may run in a macOS sandbox that lets you write to your working folder only. A command that fails with `Operation not permitted`, or a test that fails with `sandbox unavailable`, shows a limit of this review and is not a finding."
- **New contract (`RVI-FR-14`)**: the test reads the tracked `*.md` files below `skills/`, `rules/` and `docs/` from `git ls-files`, without names that end in `.vi.md` and without `docs/reports/` and `docs/superpowers/`. A call counts as complete when `--epic-dir` or `--all` follows `archive-done` in the same line. A mention in the change log does not count, because this file is outside the three folders.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_rvi_hp_11_...`) and in its docstring (`[RVI-HP-11] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario are parametrised or run in a loop inside it. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`).

## Definition of Done

- [x] Each text names its new command or reason (V2) — exit 0, 3 passed (hp_11)
- [x] Both reviewer instructions explain a refused command, and the size limits hold (V2) — exit 0, 3 passed (ar_11); dev-implementation 4414 words
- [x] No tracked English text calls `archive-done` without an epic or advises to copy foreign rows onto the branch (V2) — exit 0, 3 passed (fr_14)
- [x] The suites that read these texts pass (V3, V4, V5, V6) — exit 0: 179, 114, 39 and 41 passed
- [x] `check_document.py` finds nothing in the changed files (V7) — exit 0, 11 documents, 0 findings; ruff and mypy clean
- [x] The three assigned scenarios pass with a fresh JUnit report at `build/test-results/rvi-task-10.xml` (V8) — exit 0, 3 passed, tests="3" failures="0"

## Dependencies & Blockers

- Blocked by: [Task 08](../../epic/reviewer_isolation/task_08_dispatchers.md)
- Blocked by: [Task 09](../../epic/reviewer_isolation/task_09_review_runner.md)

## References & Rollback

- Reference HLD: [reviewer_isolation.md](../../epic/reviewer_isolation/reviewer_isolation.md)
- Reference BDD: [bdd_scenarios.md](../../epic/reviewer_isolation/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.
