---
id: "task_04_worker_pool_slug_guard_and_observation_sweep"
status: "done"
priority: "high"
assignee: null
epic: "dispatch_supervision_pool_and_full_auto_safety"
dueDate: null
created: "2026-12-18T10:30:00+07:00"
modified: "2026-12-18T06:26:05Z"
completedAt: "2026-12-18T06:26:05Z"
labels: ["architecture", "contract", "feature"]
order: "a04"
review_tier: "full"
---

# Task 04: Guard Worker Pool Epic Slug Mismatches, Surface Merge Errors with Idempotent Resume-Merge, Preserve Pass 1 Observations, and Add Observation Sweep

Epic: [dispatch_supervision_pool_and_full_auto_safety](../../epic/dispatch_supervision_pool_and_full_auto_safety/dispatch_supervision_pool_and_full_auto_safety.md)

## Requirement Analysis

Harden 2-slot worker pool branch safety, merge recovery, Pass 1 observation persistence, and pre-Gate-4 observation sweeping across `skills/dev-implementation/resources/scripts/manage_worker_pool.py` and `skills/dev-implementation/resources/scripts/audit_epic.py` (`Obs 2363, 2414`, plus the kit-side Pass 1 `observations` retention defect from `Obs 2091`; `LCD-3`):

1. **Dual-authority `--epic-slug` validation, failed-slot pre-reset guard, `MERGE_FAILED` git `stderr` & idempotent `--resume-merge` (`Obs 2363, 2123`)**: Preserve exact `_resolve_cli_epic(parser, args)` signature in `manage_worker_pool.py`, resolving `repo_root = resolve_repo_root(Path.cwd())` internally and checking **both** metadata (`task_*.md` frontmatter `epic:` / HLD) **and** checked-out branch (`git symbolic-ref --quiet --short HEAD` matching `^epic/(.+)$`) so frontmatter-vs-branch or `--epic-slug`-vs-authority mismatches (including branch-only checkouts) fail closed with `PoolError("EPIC_SLUG_MISMATCH: ...")`; add `"failed"` to `sync --status` (`preserved_failed: bool` carried in `_default_slot_counters`/`_carry_forward_slot_counters`) and guard `sync_slot()` **before** `git reset --hard` / `git clean -fd` (`L1045`) to raise `PoolError("SLOT_PRESERVED_FAILED: ...")` on dirty `failed` slots unless `--force-reset` is passed; embed git `stderr`/`stdout` in `PoolError("MERGE_FAILED: ...")`; and add `--resume-merge` to `finalize-slot` covering pre-merge and post-merge crashes idempotently.
2. **Crash-safe Pass 1 `observations` finalization journal across Fix Pass 1 (`Obs 2091` kit bug; `LCD-3`)**: Persist Pass 1 `observations` during `sync --status working --no-reset --review-file <pass1.json>` in both slot heartbeat `counters["pass1_observations"]` and git-clean-exempt `<repo_root>/.devtool/state/pool_review_state/<epic_slug>/<task_id>.json`, retain that journal across `merge_slot()` (which clears slot counters at `L1833` before `append_review_audit_note` at `L2304`), and delete it **only after** `append_review_audit_note(..., commit=True)` commits deduplicated Pass 1 + Pass 2 observations (`origin_pass`, `note_id`) into `review_audit_notes.jsonl`.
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
Scenario: [DSPF-HP-04] [Tier C - Integration] manage_worker_pool retains a crash-safe Pass 1 observations journal across merge_slot into review_audit_notes.jsonl under both tier2-short-circuit and pass2-complete
Given a temporary git repository with an initialized 2-slot worker pool for epic "demo-epic" where Pass 1 "CHANGES_REQUESTED" review JSON on slot 1 and slot 2 each contain 1 "BLOCKER" and 2 non-blocking "observations"
When "manage_worker_pool.py sync --no-reset --status working --review-file pass1.json" runs for Fix Pass 1, slot 1 completes via "finalize-slot --mode tier2-short-circuit --risk-level LOW --rationale 'small fix'", and slot 2 completes via "finalize-slot --mode pass2-complete --review-file pass2.json" (where "pass2.json" adds 1 new observation)
Then ".devtool/state/pool_review_state/demo-epic/<task_id>.json" survives "merge_slot()" heartbeat clearing, ".devtool/epic/demo_epic/review_audit_notes.jsonl" commits both Pass 1 observations on slot 1 ("origin_pass == 1") and all 3 deduplicated Pass 1 + Pass 2 observations on slot 2 with deterministic "note_id" identifiers, and the finalization journal is removed cleanly after audit commit with zero dirty worktree files

Scenario: [DSPF-EC-04] [Tier C - Integration] finalize-slot --resume-merge recovers pre-merge, post-merge, and pre-audit-commit crashes idempotently without losing Pass 1 observations
Given a 2-slot worker pool where slot 1 crashed before merge with committed task_01 (`status: "done"`) and a persisted Pass 1 observation journal, and slot 2 crashed after "git merge" of task_02 (`status: "done"`) into "epic/demo-epic" (clearing slot counters) before audit-note commit and slot reset
When "manage_worker_pool.py finalize-slot --slot 1 --task task_01 --mode tier2-short-circuit --risk-level LOW --rationale 'fix' --resume-merge" and "manage_worker_pool.py finalize-slot --slot 2 --task task_02 --mode pass2-complete --review-file pass2.json --resume-merge" execute (followed by a repeat idempotent invocation)
Then slot 1 merges cleanly into "epic/demo-epic" without duplicate task commits, commits its Pass 1 observations from the retained journal, and resets to "idle"
And slot 2 detects "<slot_branch>" is already an ancestor of "epic/demo-epic", skips "merge_slot()", flushes the deduplicated Pass 1 + Pass 2 audit note once before unlinking its journal, and resets slot 2 to "idle"

Scenario: [DSPF-ST-04] [Tier C - Integration] sweep-observations dispositions transition audit_epic.py from HUMAN_READ_REQUIRED unswept-task-observations to reasons=none while keeping exit code 0
Given a temporary epic repository whose "review_audit_notes.jsonl" contains two task review observations ("task_01:p1:0" and "task_02:p2:0") and otherwise clean task/proof evidence
When "audit_epic.py" runs before sweeping, "manage_worker_pool.py sweep-observations --epic-dir demo_epic --record task_01:p1:0 --disposition FIX_NOW --ref <commit_sha> --rationale 'fixed'" and "--record task_02:p2:0 --disposition DEFER --rationale 'doc nit'" run, and "audit_epic.py" runs again
Then the pre-sweep "audit_epic.py" run exits 0, renders "### Task review observations" showing 2 unswept items, and prints "HUMAN_READ_REQUIRED: yes reasons=unswept-task-observations"
And the post-sweep "audit_epic.py" run exits 0, reports 2 swept / 0 unswept observations, and prints "HUMAN_READ_REQUIRED: no reasons=none"

Scenario: [DSPF-AR-04] [Tier C - Integration] sweep-observations refuses DEFER on fail-open verification observations with explicit FIX_NOW and DISMISS CLI guidance
Given a "review_audit_notes.jsonl" entry "task_03:p1:0" whose observation text reads "Fallback catch block is fail-open and silently skips signature verification on error"
When "manage_worker_pool.py sweep-observations --epic-dir demo_epic --record task_03:p1:0 --disposition DEFER --rationale 'later'" executes
Then the command exits non-zero without recording a disposition and stderr prints remediation guidance naming both "--disposition FIX_NOW --ref <commit_sha>" and "--disposition DISMISS --rationale"

Scenario: [DSPF-FR-04] [Tier C - Integration] manage_worker_pool enforces dual metadata/branch EPIC_SLUG_MISMATCH guards, guards preserved failed slots on sync, and includes git merge stderr in MERGE_FAILED
Given an epic worktree ".worktrees/demo_epic" checked out on branch "epic/demo-epic" (tested both with frontmatter "epic: \"demo-epic\"", as a branch-only checkout without task files, and with conflicting frontmatter vs branch), plus a dirty "status='failed'" slot worktree
When (a) "_resolve_cli_epic(parser, args)" / "manage_worker_pool.py sync" runs with "--epic-slug wrong-slug" or conflicting metadata vs branch, (b) "sync" runs against the dirty "failed" slot without "--force-reset", and (c) "merge_slot()" encounters a conflicting edit on "epic/demo-epic"
Then (a) fails immediately with "EPIC_SLUG_MISMATCH" across frontmatter, branch-only, and metadata/branch conflict cases, (b) fails with "SLOT_PRESERVED_FAILED" leaving uncommitted slot files intact on disk, and (c) returns/raises "MERGE_FAILED" containing the concrete git conflict/stderr message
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

- **Dual-Authority `--epic-slug` Validation, Failed-Slot Reset Guard, `MERGE_FAILED` Git `stderr` & Idempotent `--resume-merge` (`manage_worker_pool.py`, `L551-L580,1040-L1230,1765-L1840,2140-L2330,2565-L2625`)**:
  - Preserve the exact signature `_resolve_cli_epic(parser: argparse.ArgumentParser, args: argparse.Namespace) -> tuple[str, str]`, resolving `repo_root = resolve_repo_root(Path.cwd())` internally. Inspect **both**:
    1. Metadata slug (`task_*.md` frontmatter `epic:` or HLD `- **Epic name**:` / `- **Epic**:` inside `<repo_root>/.worktrees/<epic_dir>` or `<repo_root>/.devtool/epic/<epic_dir>`), AND
    2. Checked-out branch slug (`git -C <epic_wt> symbolic-ref --quiet --short HEAD` matching `^epic/(.+)$` whenever `<repo_root>/.worktrees/<epic_dir>` exists).
    - If both metadata slug and branch slug exist and disagree, raise `PoolError(f"EPIC_SLUG_MISMATCH: checkout metadata slug '{meta_slug}' disagrees with branch 'epic/{branch_slug}'")`.
    - If `explicit_slug` (`args.epic_slug`) is supplied and disagrees with `discovered_slug` (`meta_slug or branch_slug`), raise `PoolError(f"EPIC_SLUG_MISMATCH: --epic-slug '{explicit_slug}' does not match checkout authority '{discovered_slug}'")` (including branch-only checkouts where `meta_slug` is absent).
  - **Failed-slot preservation guard (Finding #12)**: Add `"failed"` to `VALID_SLOT_STATUSES` / `sync --status` and add `--force-reset` (`force_reset: bool = False`) to `sync_slot()` and the `sync` CLI subparser. Add `"preserved_failed": False` and `"pass1_observations": []` to `_default_slot_counters()` and preserve both in `_carry_forward_slot_counters()`. Set `counters["preserved_failed"] = True` whenever `status == "failed"` (clearing it only when `force_reset=True` or after `finalize_slot` completes). At the top of `sync_slot()` **before** `git reset --hard` / `git clean -fd` (`L1045`), if `reset_worktree and not force_reset` and existing heartbeat has `(prev_status == "failed" or prev_counters.get("preserved_failed"))` while the slot has uncommitted changes (`git status --porcelain` non-empty) or unmerged commits ahead of `epic/<epic_slug>`, raise `PoolError("SLOT_PRESERVED_FAILED: slot holds preserved failed work; inspect or pass --force-reset to wipe")`.
  - In `merge_slot()`: capture `merge_proc` `stderr` and `stdout` (`detail = ((merge_proc.stderr or "") + "\n" + (merge_proc.stdout or "")).strip()`), abort partial merge cleanly via `git merge --abort` if in progress, and include `detail` inside the returned/raised `MERGE_FAILED: ...` error string.
  - In `finalize_slot(..., resume_merge: bool = False)`: when `resume_merge=True`:
    1. Verify slot working tree is clean (`git status --porcelain` empty) and task status in slot or main epic worktree is `"done"`.
    2. Check ancestry via `git -C <main_wt> merge-base --is-ancestor <slot_head> HEAD`:
       - If **not** ancestor (`<slot_branch>` ahead of `epic/<epic_slug>`): skip re-committing/re-ticking and run `merge_slot(...)` -> deduplicated `append_review_audit_note(...)` -> delete journal -> slot reset to `"idle"`.
       - If **already** ancestor (post-merge crash recovery): skip `merge_slot(...)`, run deduplicated `append_review_audit_note(...)` (skipping append if an entry for `(task_id, mode)` already exists in `review_audit_notes.jsonl`), delete journal, and reset slot to `"idle"`.
- **Crash-Safe Pass 1 `observations` Finalization Journal (`LCD-3`, `manage_worker_pool.py`, `L1200-L1230,1833,2231-L2316`)**:
  - During `sync --status working --no-reset --review-file <pass1.json>`, extract `p1_obs = norm_review.get("observations", [])`, store in `counters["pass1_observations"] = p1_obs`, and write git-clean-exempt `<repo_root>/.devtool/state/pool_review_state/<epic_slug>/<task_id>.json` (`{"task_id": task_id, "pass1_observations": p1_obs}`).
  - In `finalize_slot()`, read `pass1_observations` from `<repo_root>/.devtool/state/pool_review_state/<epic_slug>/<task_id>.json` (falling back to pre-merge `counters["pass1_observations"]`), **retaining** the journal across `merge_slot()` (which clears slot counters at `L1833`) and unlinking `<repo_root>/.devtool/state/pool_review_state/<epic_slug>/<task_id>.json` **strictly after** `append_review_audit_note(..., commit=True)` commits deduplicated `pass1_observations` (`origin_pass=1`, `note_id=f"{task_id}:p1:{idx}"`) + Pass 2 `observations` (`origin_pass=2`, `note_id=f"{task_id}:p2:{idx}"`) into `review_audit_notes.jsonl` (or after merge completes when `0` observations and no audit note is needed).
- **Pre-Gate-4 `sweep-observations` & `audit_epic.py` Disclosure (`Obs 2414`, `LCD-3`)**:
  - `_FAIL_OPEN_OBS_RE = re.compile(r"\b(?:fail[- ]open|skipped\s+verification|unverified\s+fallback|silent(?:ly)?\s+(?:pass|skips?))\b", re.IGNORECASE)`.
  - `manage_worker_pool.py sweep-observations --epic-dir <epic_dir> [--list] [--record <note_id> --disposition <FIX_NOW|DEFER|DISMISS> --rationale "<text>" [--ref <ref>]] [--json]`:
    - `FIX_NOW` requires non-empty `--ref <commit_sha>`.
    - `DEFER` on an observation matching `_FAIL_OPEN_OBS_RE` fails (`PoolError` / exit `1`) printing: `"DEFER rejected: observation '<note_id>' mentions a fail-open check pattern. Use '--disposition FIX_NOW --ref <commit_sha>' if this is a real defect, or '--disposition DISMISS --rationale \"<verified code evidence>\"' if the mention is benign/affirmative."`
    - Valid dispositions append/upsert into `.devtool/epic/<epic_dir>/review_observation_dispositions.jsonl`.
  - In `audit_epic.py`: add `### Task review observations` (`None` when `review_audit_notes.jsonl` is absent or holds `0` observations) and add `"unswept-task-observations"` to `human_read_reasons` iff `unswept_count > 0` (keeping `audit_epic.py` exit `0`).

## Definition of Done

- [x] `_resolve_cli_epic` rejects mismatched `--epic-slug` with `EPIC_SLUG_MISMATCH`, `merge_slot` includes git `stderr`/`stdout` on `MERGE_FAILED`, and `finalize-slot --resume-merge` recovers both pre-merge and post-merge states idempotently (V2, V3) — exit 0, V2 6 passed, V3 112 passed + 10 subtests passed
- [x] Pass 1 `observations` survive Fix Pass 1 into `review_audit_notes.jsonl` under both `tier2-short-circuit` and `pass2-complete` with zero dirty sidecar files (V2, V3) — exit 0, V2 6 passed, V3 112 passed + 10 subtests passed
- [x] `sweep-observations` enforces the fail-open `DEFER` guard with `FIX_NOW`/`DISMISS` guidance and transitions `audit_epic.py` from `unswept-task-observations` to `HUMAN_READ_REQUIRED: no reasons=none` while preserving all existing `audit_epic.py` suites (V2, V3) — exit 0, V2 6 passed, V3 112 passed + 10 subtests passed
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (V4) — exit 0, all checks passed, 3 source files clean
- [x] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/dspf-task-04.xml` (V5) — exit 0, 6 passed, fresh build/test-results/dspf-task-04.xml

## Dependencies & Blockers

- Blocked by [Task 02](../../epic/dispatch_supervision_pool_and_full_auto_safety/task_02_full_auto_decision_schema_and_pivot_cap.md).

## References & Rollback

- Reference HLD: [dispatch_supervision_pool_and_full_auto_safety.md](../../epic/dispatch_supervision_pool_and_full_auto_safety/dispatch_supervision_pool_and_full_auto_safety.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/manage_worker_pool.py` and `skills/dev-implementation/resources/scripts/audit_epic.py`; delete `tests/test_dspf_pool_slug_and_observations_integration.py`.
