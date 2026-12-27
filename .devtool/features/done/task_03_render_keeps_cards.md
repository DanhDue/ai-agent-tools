---
id: "task_03_render_keeps_cards"
status: "done"
priority: "high"
assignee: null
epic: "claim_evidence_rules"
dueDate: null
created: "2026-12-27T00:00:00Z"
modified: "2026-12-27T15:26:48Z"
completedAt: "2026-12-27T15:26:48Z"
labels: ["feature", "bugfix"]
order: "a03"
review_tier: "full"
---

# Task 03: Render Keeps the Cards That a Person Wrote

Epic: [claim_evidence_rules](../../epic/claim_evidence_rules/claim_evidence_rules.md)

## Requirement Analysis

`sync_task_status.py render` deletes every card under `.devtool/features/` that has the label of the epic and no file in the epic folder (Unit 7 of the spec, observation 2539). That is right for the copy of a renamed task and wrong for a card that a person wrote. The deletion prints nothing.

1. **Ask git**: a card is a copy only when the epic folder once held a file of its name. Then it is removed, and the output names the commit.
2. **Keep and name the rest**: every other card stays, and the output names it. Without an answer of git nothing is removed.
3. **Readiness names the card**: its stop about the number of cards stays, and says which card it is and what to do.

This task carries doubt LCD-2: the history of git tells a copy from a card only when the author committed the task file before renaming it. In Stage 2 a rename before the first commit is usual, so the output and readiness say what to do with such a copy (`[SE-10]`).

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/sync_task_status.py`
- `skills/dev-implementation/resources/scripts/check_epic_readiness.py`
- `skills/dev-implementation/resources/scripts/test_sync_task_status.py` (amend) — its stale copy never was a file of the epic, so `render` now keeps it; the test commits the epic file first and removes it then
- `tests/test_cer_render_integration.py` (new)

Read-only context:
- `.devtool/epic/claim_evidence_rules/claim_evidence_rules.md`
- `.devtool/epic/claim_evidence_rules/bdd_scenarios.md`
- `.devtool/epic/claim_evidence_rules/2026-12-27-claim-evidence-rules-design.md`
- `skills/dev-implementation/resources/scripts/package_epic.py`
- `skills/dev-implementation/resources/scripts/compute_execution_order.py`
- `tests/dtrp_support.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- A stale copy is a nuisance, a deleted card is a loss. So every doubt keeps the card.
- Links do not tell the two apart: many cards of persons link into an epic folder, and copies in two repositories do not. The spec measured that.
- The plain `git log` prints nothing for a file that came and went on a side branch. `--full-history` finds it (`[SE-01]`).
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run` and no `<profile>-cli` alias.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `acf7203a`; an earlier task may have moved them, the symbol names stay):
  - `skills/dev-implementation/resources/scripts/sync_task_status.py`: `render_epic_tasks` (`L2808-L2888`), the block `# Clean up orphan mirrors` (`L2874-L2886`); new `cards_without_epic_file`, new `_last_commit_of_epic_file`
  - `skills/dev-implementation/resources/scripts/check_epic_readiness.py`: `check_preflight` (`L184-L220`), the finding `task mirror count`
- **Downstream Callers**: `render_epic_tasks` is called by `main` of the same file and by `package_epic.py:949` (only with `--reground`). Suites: `skills/dev-implementation/resources/scripts/test_sync_task_status.py`, `skills/dev-implementation/resources/scripts/test_check_epic_readiness.py`, `tests/test_fpg_english_only_and_ownership.py`, `tests/test_gmt_readiness_integration.py`, `tests/test_tpdr_revise_links_and_readiness_integration.py`, `tests/test_tpdr_e2e_acceptance_integration.py`, `tests/test_task_contract_ergonomics_e2e.py`, `tests/test_dtrp_red_row_hint_integration.py`, `tests/test_lte_lean_output.py`, `tests/test_slqr_task_and_plan_contracts.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: CER-HP-04, CER-EC-02, CER-ST-02, CER-FR-01

```gherkin
Scenario: [CER-HP-04] [Tier C - Integration] render removes the copy of a renamed task and keeps a card that a person wrote
Given the demo epic, whose file "task_02_old.md" was committed and later renamed to "task_02_second.md", its old copy under ".devtool/features/", the copy "task_03_draft.md" of a task that was renamed before any commit, and a card "task_90_by_hand.md" with the label of the epic that never was in the epic folder
When "sync_task_status.py render demo" runs
Then it exits 0, the copy "task_02_old.md" is gone, the two other cards are unchanged, and the output holds "Removed stale copy: .devtool/features/task_02_old.md (its epic file was last changed in " with a commit id, and for each of the two other cards a line like "Kept: .devtool/features/task_90_by_hand.md has the label of epic demo, but git has no record of it in the epic folder"

Scenario: [CER-EC-02] [Tier C - Integration] render finds the history of a task on a merged side branch and in "done"
Given the demo epic, a file "task_03_side.md" that was added and deleted again on a side branch which was then merged, its copy under ".devtool/features/", and a hand-written card with the label of the epic under ".devtool/features/done/"
When "sync_task_status.py render demo" runs
Then the copy of "task_03_side.md" is removed with a commit id, and the card under "done/" is kept and named

Scenario: [CER-ST-02] [Tier C - Integration] readiness names the card that it cannot plan, and passes when the card is moved
Given the demo epic with two task files, their copies, and two hand-written cards, "task_90_by_hand.md" with the label "demo" and "task_notes.md" with the label "[demo](../epic/demo/demo.md)"
When "check_epic_readiness.py demo" runs, the label of both cards is changed to "other", and the check runs again
Then the first run has the line "task mirror count: 4 matched, 2 in the epic directory; without an epic file: task_90_by_hand.md, task_notes.md (give each card another epic label, move it into the epic, or delete it when it is the copy of a renamed task)", and the second has no line about the task mirror count

Scenario: [CER-FR-01] [Tier C - Integration] render deletes nothing when git cannot answer
Given the demo epic in a folder without git, and the same in a repository where "git log" fails
When "render_epic_tasks" runs with an extra card that has the label of the epic
Then the card stays in both cases and is named with "Kept: ", and the return value holds the two task files
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_cer_render_integration.py::test_cer_hp_04_render_removes_the_copy_of_a_renamed_task_and_keeps_a_card_that_a_person_wrote` | exit 1; contains "AssertionError" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_cer_render_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_sync_task_status.py skills/dev-implementation/resources/scripts/test_check_epic_readiness.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_english_only_and_ownership.py tests/test_gmt_readiness_integration.py tests/test_tpdr_revise_links_and_readiness_integration.py tests/test_tpdr_e2e_acceptance_integration.py tests/test_task_contract_ergonomics_e2e.py tests/test_dtrp_red_row_hint_integration.py tests/test_lte_lean_output.py tests/test_slqr_task_and_plan_contracts.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/sync_task_status.py skills/dev-implementation/resources/scripts/check_epic_readiness.py skills/dev-implementation/resources/scripts/test_sync_task_status.py tests/test_cer_render_integration.py && ruff format --check skills/dev-implementation/resources/scripts/sync_task_status.py skills/dev-implementation/resources/scripts/check_epic_readiness.py tests/test_cer_render_integration.py && mypy --ignore-missing-imports --follow-imports=silent skills/dev-implementation/resources/scripts/sync_task_status.py skills/dev-implementation/resources/scripts/check_epic_readiness.py skills/dev-implementation/resources/scripts/test_sync_task_status.py tests/test_cer_render_integration.py` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/cer-task-03.xml tests/test_cer_render_integration.py` | exit 0; results build/test-results/cer-task-03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`cards_without_epic_file(root: Path, epic_dir: str, labels: set[str]) -> list[Path]`)**: the files `task_*.md` of `.devtool/features/` and `.devtool/features/done/`, without those that end in `.vi.md`, for which `sanitize_slug` of the `epic` label is in `labels`, and whose name is not a file of the epic folder; sorted by path. The file pattern and the label rule are the ones of `scan_tasks` (`compute_execution_order.py:100-145`), which gives readiness its count. `render_epic_tasks` passes the four spellings that it uses today. Readiness passes only the sanitized `ctx.epic_slug`, so it names exactly the cards that it counted too much.
- **New contract (`_last_commit_of_epic_file(root: Path, epic_dir: str, name: str) -> str`)**: `git -C <root> log -1 --full-history --format=%h -- .devtool/epic/<epic_dir>/<name>`. An empty text when git is missing, fails or finds nothing.
- **New contract (output of `render_epic_tasks`)**: one line for each such card on standard output, before the line `Rendered <n> tasks...` of the program: `Removed stale copy: <path> (its epic file was last changed in <commit>)` or `Kept: <path> has the label of epic <epic_dir>, but git has no record of it in the epic folder`. When git gave no answer because it is missing or failed, the second line ends with `, and git could not be asked` in place of `, but git has no record of it in the epic folder`. Paths are relative to the root. The return value and the exit code do not change.
- **New contract (readiness)**: `task mirror count: <m> matched, <n> in the epic directory; without an epic file: <names> (give each card another epic label, move it into the epic, or delete it when it is the copy of a renamed task)`. The names are file names, at most three, then `and <k> more`. When no such card exists, the message ends after `in the epic directory` as today.
- **Source (`compute_execution_order.py`)**: it picks cards by their label. So a kept card with the label would be planned as a task, and the stop of readiness is right.
- **New contract (`test_TCAE_ST_01_orphan_mirrors_and_location_aware_links`)**: the test commits `task_99_obsolete.md` in the epic folder, removes it there, commits again, and then renders. Its assertions stay. `skills/dev-implementation/resources/scripts/test_sync_task_status.py` fails `ruff format --check` on `main` already, so V5 leaves it out of the format check; it is not reformatted.
- **New contract (`CER-FR-01`)**: the failing git is a small program of the name `git` in a folder at the front of `PATH`, which fails for `log` and passes everything else on to the real one.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_cer_hp_04_...`) and in its docstring (`[CER-HP-04] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario run in a loop inside it. Each `assert` that proves the scenario has a message, so that a failure prints `AssertionError`. The module under test is imported inside the test function or a fixture, never at the top of the test file. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, asks a server or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. Mail addresses in tests use the reserved domains only.

## Definition of Done

- [x] The copy of a renamed task is removed with its commit, a card of a person stays with its content unchanged (V2) — V2 exit 0, 4 passed; CER-HP-04 checks the commit id, the two kept cards and a `.vi.md` card that stays unnamed
- [x] A file from a merged side branch and a card under `done/` are judged right (V2) — V2 exit 0, 4 passed; CER-EC-02 shows that the plain `git log` prints nothing for the side-branch file, `--full-history` finds it
- [x] Without an answer of git nothing is removed (V2) — V2 exit 0, 4 passed; CER-FR-01 runs a folder without git, a failing `git log` and a missing `git`
- [x] Readiness names each card that it counted too much and the ways out, and passes after the labels were changed (V2) — V2 exit 0, 4 passed; CER-ST-02 also checks the cut at three names with `and 2 more`
- [x] The amended test commits the epic file first and keeps its assertions (V3) — V3 exit 0, 90 passed, 9 subtests passed
- [x] The suites that render or check an epic pass (V3, V4) — V3 exit 0, 90 passed; V4 exit 0, 93 passed
- [x] Each new test of a RED row failed on the code before the change, for the reason that the task describes (V1) — V1 exit 1, `AssertionError`, 1 failed; the card of a person was deleted by the old code
- [x] The static checks pass on the files of this task (V5) — V5 exit 0; ruff check and ruff format --check clean, mypy no issues in 4 files
- [x] The 4 assigned scenarios pass with a fresh JUnit report at `build/test-results/cer-task-03.xml` (V6) — V6 exit 0, 4 passed; report written to `build/test-results/cer-task-03.xml`

## Dependencies & Blockers

- Blocked by: [Task 02](../../epic/claim_evidence_rules/task_02_old_text_runs.md)

## References & Rollback

- Reference HLD: [claim_evidence_rules.md](../../epic/claim_evidence_rules/claim_evidence_rules.md)
- Reference BDD: [bdd_scenarios.md](../../epic/claim_evidence_rules/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its functions; no data migration is needed.
