---
id: "task_04_worker_pool_slug_guard_and_observation_sweep"
status: "todo"
priority: "high"
assignee: null
epic: "dispatch_supervision_pool_and_full_auto_safety"
dueDate: null
created: "2026-12-18T10:30:00+07:00"
modified: "2026-12-18T10:30:00+07:00"
completedAt: null
labels: ["architecture", "contract", "feature"]
order: "a04"
review_tier: "full"
---

# Task 04: Guard Worker Pool Epic Slug Mismatches, Surface Merge Errors with Idempotent Resume-Merge, Preserve Pass 1 Observations, and Add Observation Sweep

Epic: [dispatch_supervision_pool_and_full_auto_safety](../epic/dispatch_supervision_pool_and_full_auto_safety/dispatch_supervision_pool_and_full_auto_safety.md)

## Requirement Analysis

Harden 2-slot worker pool branch safety, merge recovery, Pass 1 observation persistence, and pre-Gate-4 observation sweeping across `skills/dev-implementation/resources/scripts/manage_worker_pool.py` and `skills/dev-implementation/resources/scripts/audit_epic.py` (`Obs 2363, 2414`, plus the kit-side Pass 1 `observations` retention defect from `Obs 2091`; `LCD-3`):

1. **`--epic-slug` checkout validation, `MERGE_FAILED` git `stderr` & idempotent `--resume-merge` (`Obs 2363`)**: In `_resolve_cli_epic()`, cross-check explicit `--epic-slug` against `_discover_epic_slug_from_checkout(epic_wt, epic_dir)` whenever `<primary>/.worktrees/<epic_dir>` exists, failing fast with `PoolError("EPIC_SLUG_MISMATCH: ...")` on mismatch; capture and embed git `stderr`/`stdout` in `PoolError("MERGE_FAILED: ...")` inside `merge_slot()`; and add `--resume-merge` to `finalize-slot` covering both unmerged slot commits (`<slot_branch>` ahead of `epic/<epic_slug>`, `task_status == "done"`) and post-merge crashes (`<slot_branch>` already an ancestor of `epic/<epic_slug>`, `task_status == "done"` -> skipping `merge_slot()` and finishing deduplicated audit-note flush + slot reset idempotently).
2. **Durable Pass 1 `observations` carry-forward across Fix Pass 1 (`Obs 2091` kit bug; `LCD-3`)**: Persist Pass 1 `observations` during `sync --status working --no-reset --review-file <pass1.json>` in both slot heartbeat `counters["pass1_observations"]` and `<epic_wt>/.devtool/epic/<epic_dir>/evidence/<task_id>.review_state.json`, merge deduplicated Pass 1 + Pass 2 observations (`origin_pass`, `note_id`) into `review_audit_notes.jsonl` under `tier2-short-circuit` and `pass2-complete`, and remove `<task_id>.review_state.json` cleanly before commit so zero sidecar files remain dirty.
3. **Mechanical `sweep-observations` & `audit_epic.py` disclosure (`Obs 2414`; `LCD-3`)**: Add `manage_worker_pool.py sweep-observations --epic-dir <epic_dir>` (`--list` and `--record <note_id> --disposition <FIX_NOW|DEFER|DISMISS> --rationale "<text>" [--ref <ref>] [--json]`), rejecting `DEFER` on fail-open verification keywords (`fail-open`, `skipped verification`, `unverified fallback`, `silent pass`) with explicit `FIX_NOW --ref <commit_sha>` and `DISMISS --rationale "<verified code evidence>"` CLI guidance; and add `### Task review observations` + conditional `unswept-task-observations` `HUMAN_READ_REQUIRED` reason in `audit_epic.py` (keeping `exit 0` and preserving `HUMAN_READ_REQUIRED: no reasons=none` when clean).

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/manage_worker_pool.py`
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `tests/test_dspf_pool_slug_and_observations_integration.py` (new)

Read-only context:
- `.devtool/epic/dispatch_supervision_pool_and_full_auto_safety/dispatch_supervision_pool_and_full_auto_safety.md`
- `.devtool/epic/dispatch_supervision_pool_and_full_auto_safety/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`
- `skills/dev-implementation/resources/scripts/test_audit_epic.py`
- `tests/test_trc_worker_pool_triage.py`
- `tests/test_dtrp_audit_critic_integration.py`
- `tests/test_vint_audit_and_flag_integration.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Removing `<task_id>.review_state.json` after reading its `pass1_observations` prior to `git add` / commit inside `finalize-slot` (`LCD-3`) guarantees durability across intermediate `sync` heartbeat rewrites without leaving untracked sidecars in the slot or epic worktree.
- Appending `unswept-task-observations` to `HUMAN_READ_REQUIRED` strictly when `>= 1` observation in `review_audit_notes.jsonl` lacks a recorded disposition preserves `HUMAN_READ_REQUIRED: no reasons=none` across all existing `audit_epic.py` test suites (`test_dtrp_audit_critic_integration.py`, `test_vint_audit_and_flag_integration.py`).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/manage_worker_pool.py` (`2986` lines): review payload normalization (`L551-L580`), `sync_slot` (`L1140-L1250`), `merge_slot` (`L1765-L1810`), `append_review_audit_note` / `finalize_slot` (`L2130-L2330`), `_discover_epic_slug_from_checkout` / `_resolve_cli_epic` (`L2550-L2630`), and CLI subparsers (`L2750-L2986`).
  - `skills/dev-implementation/resources/scripts/audit_epic.py` (`612` lines): human-read reason aggregation and report rendering (`L420-L612`).
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`, `skills/dev-implementation/resources/scripts/test_audit_epic.py`, `tests/test_trc_worker_pool_triage.py`, `tests/test_plq_worker_pool_polyglot.py`, `tests/test_dtrp_audit_critic_integration.py`, `tests/test_vint_audit_and_flag_integration.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 95% branch coverage on `_resolve_cli_epic`, `merge_slot`, `finalize_slot` (`--resume-merge` + `pass1_observations`), `sweep_observations`, and `audit_epic` observation auditing.

### BDD SCENARIOS

Covers: DSPF-HP-04, DSPF-EC-04, DSPF-ST-04, DSPF-AR-04, DSPF-FR-04

```gherkin
Scenario: [DSPF-HP-04] [Tier C - Integration] manage_worker_pool preserves Pass 1 non-blocking observations across Fix Pass 1 into review_audit_notes.jsonl under both tier2-short-circuit and pass2-complete
Given a temporary git repository with an initialized 2-slot worker pool for epic "demo-epic" where Pass 1 "CHANGES_REQUESTED" review JSON on slot 1 and slot 2 each contain 1 "BLOCKER" and 2 non-blocking "observations"
When "manage_worker_pool.py sync --no-reset --status working --review-file pass1.json" runs for Fix Pass 1, slot 1 completes via "finalize-slot --mode tier2-short-circuit --risk-level LOW --rationale 'small fix'", and slot 2 completes via "finalize-slot --mode pass2-complete --review-file pass2.json" (where "pass2.json" adds 1 new observation)
Then ".devtool/epic/demo_epic/review_audit_notes.jsonl" preserves both Pass 1 observations on slot 1 ("origin_pass == 1") and all 3 deduplicated Pass 1 + Pass 2 observations on slot 2 with deterministic "note_id" identifiers, and zero "*.review_state.json" sidecar files remain dirty or untracked

Scenario: [DSPF-EC-04] [Tier C - Integration] finalize-slot --resume-merge recovers both unmerged slot commits and post-merge crashed slots idempotently
Given a 2-slot worker pool where slot 1 already committed task_01 (`status: "done"`) ahead of "epic/demo-epic" before a resolved merge conflict, and slot 2 already completed "git merge" of task_02 (`status: "done"`) into "epic/demo-epic" before crashing prior to audit-note flush and slot reset
When "manage_worker_pool.py finalize-slot --slot 1 --task task_01 --mode pass1-approved --resume-merge" and "manage_worker_pool.py finalize-slot --slot 2 --task task_02 --mode pass2-complete --review-file pass2.json --resume-merge" execute
Then slot 1 merges cleanly into "epic/demo-epic" without creating duplicate task commits and resets to "idle"
And slot 2 detects "<slot_branch>" is already an ancestor of "epic/demo-epic", skips "merge_slot()" without error, flushes the missing Pass 2 audit note once, and resets slot 2 to "idle"

Scenario: [DSPF-ST-04] [Tier C - Integration] sweep-observations dispositions transition audit_epic.py from HUMAN_READ_REQUIRED unswept-task-observations to reasons=none while keeping exit code 0
Given a temporary epic repository whose "review_audit_notes.jsonl" contains two task review observations ("task_01:p1:0" and "task_02:p2:0") and otherwise clean task/proof evidence
When "audit_epic.py" runs before sweeping, "manage_worker_pool.py sweep-observations --epic-dir demo_epic --record task_01:p1:0 --disposition FIX_NOW --ref <commit_sha> --rationale 'fixed'" and "--record task_02:p2:0 --disposition DEFER --rationale 'doc nit'" run, and "audit_epic.py" runs again
Then the pre-sweep "audit_epic.py" run exits 0, renders "### Task review observations" showing 2 unswept items, and prints "HUMAN_READ_REQUIRED: yes reasons=unswept-task-observations"
And the post-sweep "audit_epic.py" run exits 0, reports 2 swept / 0 unswept observations, and prints "HUMAN_READ_REQUIRED: no reasons=none"

Scenario: [DSPF-AR-04] [Tier C - Integration] sweep-observations refuses DEFER on fail-open verification observations with explicit FIX_NOW and DISMISS CLI guidance
Given a "review_audit_notes.jsonl" entry "task_03:p1:0" whose observation text reads "Fallback catch block is fail-open and silently skips signature verification on error"
When "manage_worker_pool.py sweep-observations --epic-dir demo_epic --record task_03:p1:0 --disposition DEFER --rationale 'later'" executes
Then the command exits non-zero without recording a disposition and stderr prints remediation guidance naming both "--disposition FIX_NOW --ref <commit_sha>" and "--disposition DISMISS --rationale"

Scenario: [DSPF-FR-04] [Tier C - Integration] manage_worker_pool rejects mismatched --epic-slug with EPIC_SLUG_MISMATCH and includes git merge stderr in MERGE_FAILED
Given an epic worktree ".worktrees/demo_epic" whose task frontmatter declares "epic: \"demo-epic\"" on branch "epic/demo-epic"
When (a) "manage_worker_pool.py sync --epic-dir demo_epic --epic-slug wrong-slug --slot 1 --task task_01" runs, and (b) "merge_slot()" encounters a conflicting edit on "epic/demo-epic"
Then (a) fails immediately with "EPIC_SLUG_MISMATCH" naming both "'wrong-slug'" and "'demo-epic'" without mutating slot branches
And (b) raises/returns "MERGE_FAILED" containing the concrete git conflict/stderr message naming the conflicting file
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_pool_slug_and_observations_integration.py::test_dspf_hp_04_pass1_observations_preserved_across_fix_pass1` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_pool_slug_and_observations_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_manage_worker_pool.py skills/dev-implementation/resources/scripts/test_audit_epic.py tests/test_trc_worker_pool_triage.py tests/test_plq_worker_pool_polyglot.py tests/test_dtrp_audit_critic_integration.py tests/test_vint_audit_and_flag_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/manage_worker_pool.py skills/dev-implementation/resources/scripts/audit_epic.py tests/test_dspf_pool_slug_and_observations_integration.py && ruff format --check tests/test_dspf_pool_slug_and_observations_integration.py && mypy skills/dev-implementation/resources/scripts/manage_worker_pool.py skills/dev-implementation/resources/scripts/audit_epic.py tests/test_dspf_pool_slug_and_observations_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dspf-task-04.xml tests/test_dspf_pool_slug_and_observations_integration.py` | exit 0; results build/test-results/dspf-task-04.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **`--epic-slug` Checkout Validation, `MERGE_FAILED` Git `stderr` & Idempotent `--resume-merge` (`manage_worker_pool.py`, `L1765-L1810,2140-L2330,2600-L2625`)**:
  - In `_resolve_cli_epic(repo_root, args)`: when `explicit_slug` (`args.epic_slug`) is supplied and `(repo_root / ".worktrees" / epic_dir).is_dir()` (or `(repo_root / ".devtool" / "epic" / epic_dir)` has task mirrors), call `discovered = _discover_epic_slug_from_checkout(checkout_or_root, epic_dir)`; if `discovered` is non-empty and `discovered != explicit_slug`, raise `PoolError(f"EPIC_SLUG_MISMATCH: --epic-slug '{explicit_slug}' does not match checkout frontmatter/branch slug '{discovered}'")`.
  - In `merge_slot()`: capture `merge_proc` `stderr` and `stdout` (`detail = ((merge_proc.stderr or "") + "\n" + (merge_proc.stdout or "")).strip()`), abort partial merge cleanly via `git merge --abort` if in progress, and include `detail` inside the returned/raised `MERGE_FAILED: ...` error string.
  - In `finalize_slot(..., resume_merge: bool = False)`: when `resume_merge=True`:
    1. Verify slot working tree is clean (`git status --porcelain` empty after removing any `<task_id>.review_state.json` sidecar) and task status in slot or main epic worktree is `"done"`.
    2. Check ancestry via `git -C <main_wt> merge-base --is-ancestor <slot_head> HEAD`:
       - If **not** ancestor (`<slot_branch>` ahead of `epic/<epic_slug>`): skip re-committing/re-ticking and run `merge_slot(...)` -> deduplicated `append_review_audit_note(...)` -> slot reset to `"idle"`.
       - If **already** ancestor (post-merge crash recovery): skip `merge_slot(...)`, run deduplicated `append_review_audit_note(...)` (skipping append if an entry for `(task_id, mode)` already exists in `review_audit_notes.jsonl`), and reset slot to `"idle"`.
- **Pass 1 `observations` Retention (`LCD-3`, `manage_worker_pool.py`, `L1200-L1230,2231-L2316`)**:
  - During `sync --status working --no-reset --review-file <pass1.json>`, extract `p1_obs = norm_review.get("observations", [])`, store in `counters["pass1_observations"] = p1_obs`, and write `<main_wt>/.devtool/epic/<epic_dir>/evidence/<task_id>.review_state.json` (`{"task_id": task_id, "pass1_observations": p1_obs}`).
  - In `finalize_slot()`, read and unlink `<main_wt>/.devtool/epic/<epic_dir>/evidence/<task_id>.review_state.json` (and any slot copy) *before* git status/commit checks; merge deduplicated `pass1_observations` (`origin_pass=1`, `note_id=f"{task_id}:p1:{idx}"`) + Pass 2 `observations` (`origin_pass=2`, `note_id=f"{task_id}:p2:{idx}"`) into `audit_entry["observations"]` and `audit_entry["observation_records"]` across `pass1-approved`, `tier2-short-circuit`, and `pass2-complete` whenever `>= 1` observation exists!
- **Pre-Gate-4 `sweep-observations` & `audit_epic.py` Disclosure (`Obs 2414`, `LCD-3`)**:
  - `_FAIL_OPEN_OBS_RE = re.compile(r"\b(?:fail[- ]open|skipped\s+verification|unverified\s+fallback|silent(?:ly)?\s+(?:pass|skips?))\b", re.IGNORECASE)`.
  - `manage_worker_pool.py sweep-observations --epic-dir <epic_dir> [--list] [--record <note_id> --disposition <FIX_NOW|DEFER|DISMISS> --rationale "<text>" [--ref <ref>]] [--json]`:
    - `FIX_NOW` requires non-empty `--ref <commit_sha>`.
    - `DEFER` on an observation matching `_FAIL_OPEN_OBS_RE` fails (`PoolError` / exit `1`) printing: `"DEFER rejected: observation '<note_id>' mentions a fail-open check pattern. Use '--disposition FIX_NOW --ref <commit_sha>' if this is a real defect, or '--disposition DISMISS --rationale \"<verified code evidence>\"' if the mention is benign/affirmative."`
    - Valid dispositions append/upsert into `.devtool/epic/<epic_dir>/review_observation_dispositions.jsonl`.
  - In `audit_epic.py`: add `### Task review observations` (`None` when `review_audit_notes.jsonl` is absent or holds `0` observations) and add `"unswept-task-observations"` to `human_read_reasons` iff `unswept_count > 0` (keeping `audit_epic.py` exit `0`).

## Definition of Done

- [ ] `_resolve_cli_epic` rejects mismatched `--epic-slug` with `EPIC_SLUG_MISMATCH`, `merge_slot` includes git `stderr`/`stdout` on `MERGE_FAILED`, and `finalize-slot --resume-merge` recovers both pre-merge and post-merge states idempotently (V2, V3)
- [ ] Pass 1 `observations` survive Fix Pass 1 into `review_audit_notes.jsonl` under both `tier2-short-circuit` and `pass2-complete` with zero dirty sidecar files (V2, V3)
- [ ] `sweep-observations` enforces the fail-open `DEFER` guard with `FIX_NOW`/`DISMISS` guidance and transitions `audit_epic.py` from `unswept-task-observations` to `HUMAN_READ_REQUIRED: no reasons=none` while preserving all existing `audit_epic.py` suites (V2, V3)
- [ ] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (V4)
- [ ] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/dspf-task-04.xml` (V5)

## Dependencies & Blockers

- Blocked by [Task 02](../epic/dispatch_supervision_pool_and_full_auto_safety/task_02_full_auto_decision_schema_and_pivot_cap.md).

## References & Rollback

- Reference HLD: [dispatch_supervision_pool_and_full_auto_safety.md](../epic/dispatch_supervision_pool_and_full_auto_safety/dispatch_supervision_pool_and_full_auto_safety.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/manage_worker_pool.py` and `skills/dev-implementation/resources/scripts/audit_epic.py`; delete `tests/test_dspf_pool_slug_and_observations_integration.py`.
