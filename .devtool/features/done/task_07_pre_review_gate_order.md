---
id: "task_07_pre_review_gate_order"
status: "done"
priority: "high"
assignee: null
epic: "gate4_throughput"
dueDate: null
created: "2026-12-01T17:30:00+07:00"
modified: "2026-12-01T12:33:45Z"
completedAt: "2026-12-01T12:33:45Z"
labels: ["architecture", "lifecycle", "contract"]
order: "a07"
review_tier: "full"
---

# Task 07: Pre-Review Gate on Profile pr and One Gate 4 on Profile epic

Epic: [gate4_throughput](../../epic/gate4_throughput/gate4_throughput.md)

## Requirement Analysis

Stage 3 runs full Gate 4 (`epic` profile) before cross-model review. Review round 1 requested
changes in 7 of 9 archived epics, so the certified SHA was superseded and Gate 4 ran in full again.
Change the order: after the tasks are merged, run a Pre-Review Gate (`audit_epic.py`, BDD
traceability and quality profile `pr`), so the reviewer never receives code that fails compilation,
type checks or unit tests; run cross-model review to convergence; then run Gate 4 with profile
`epic` once and mark it complete. Enforce the order mechanically: only an `epic` receipt can be
marked complete, and code review refuses a SHA without a passing `pr` or `epic` receipt unless
`--no-receipt-check` is given. Update the lifecycle runner, three skills, two references and
`CRITICAL_RULES.md` section 5 within their size caps (`[SE-05]`, `[SE-09]`).

## Files

Allowed files:
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `skills/dev-lifecycle/SKILL.md`
- `skills/dev-implementation/SKILL.md`
- `skills/cross-model-review/SKILL.md`
- `rules/CRITICAL_RULES.md`
- `skills/dev-lifecycle/references/governance-checklists.md`
- `skills/dev-lifecycle/references/orchestration-roles.md`
- `tests/test_token_throttling_acceptance.py`
- `tests/test_g4t_pre_review_gate.py` (new)

Read-only context:
- `.devtool/epic/gate4_throughput/gate4_throughput.md`
- `.devtool/epic/gate4_throughput/bdd_scenarios.md`
- `tests/test_lifecycle_runner.py`
- `tests/test_gfhs_fast_path_and_runner.py`
- `tests/test_gfhs_end_to_end_acceptance.py`
- `tests/test_slqr_receipt_coverage_and_scaffolder.py`
- `tests/test_fpg_governance_text.py`
- `skills/dev-lifecycle/references/autonomous-mode.md`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`, `d3nexus:python-quality-check` and
  `d3nexus:writing-skills`.
- The existing `pr` profile of every manifest already holds the cheap deterministic checks, so no
  new profile is introduced.
- One receipt file with a `profile` field is enough: `rebind_gate4_receipt_if_code_unchanged`
  already compares the profile, and `mark_gate4_complete_on_receipt` gains the same check.
- Size-capped files are trimmed by moving bulk to `references/`; no cap is raised.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (4521 lines): `sync_gate_ledger` (`L1287-L1310`); `run` (`L1312-L1424`, stage hand-over
    at `L1385-L1394`); `_build_gate4_verifier_prompt` (`L3008-L3099`, profile literal at `L3079`);
    `run_gate4` (`L3128-L3280`, ledger sync at `L3214-L3219`); `_try_fast_path_gate4_rebind`
    (`L4009-L4081`); `_complete_post_review_gate4` (`L4083-L4101`); `step_cross_model_review`
    (`L4103-L4270`, review `run` subprocess at `L4132-L4134`); `PipelineState` (`L451-L464`,
    field `last_verdict`); `save_state` (`L1269`).
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (2497 lines): `mark_gate4_complete_on_receipt` (`L966-L1061`, status check at
    `L987-L988`); `verify_polyglot_execution` (`L2100-L2251`; receipt removal on a blocked registry
    at `L2120-L2124`, receipt write and removal at `L2222-L2250`).
  - `skills/dev-implementation/resources/scripts/run_external_review.py` (3393 lines): `_completed_rounds_count` (`L1831-L1842`); `run` (`L2007-L2168`,
    clean-tree refusal at `L2046`); `main` runner arguments (`L3291-L3336`).
  - `tests/test_token_throttling_acceptance.py` (1221 lines): the code-review call in `test_tto_hp_08_end_to_end_pipeline`
    (`L667-L687`), which runs before any quality receipt exists.
  - `skills/dev-lifecycle/SKILL.md` (186 lines, 2475 of 2500 words): Stage 3 sequence (`L25`), Automated Review Pipeline
    (`L115-L119`), Gate 4 criteria (`L123-L135`), Red Flags (`L164-L168`).
  - `skills/dev-implementation/SKILL.md` (347 lines, 4342 of 4500 words): Gate 4 command (`L283`),
    post-Gate-4 steps (`L302-L311`).
  - `skills/cross-model-review/SKILL.md` (122 lines): In-Lifecycle Mode (`L18`), acceptance (`L103`).
  - `rules/CRITICAL_RULES.md` (86 lines, 8170 of 8192 bytes, 980 of 1000 words): section 5 item 2 (`L41`).
  - `skills/dev-lifecycle/references/governance-checklists.md` (153 lines): `L22-L28`;
    `skills/dev-lifecycle/references/orchestration-roles.md` (109 lines): `L96`.
  - `tests/test_g4t_pre_review_gate.py` (new): Tier C1 tests for the seven covered scenarios.
- **Downstream Callers**: `tests/test_lifecycle_runner.py`, `tests/test_gfhs_fast_path_and_runner.py`,
  `tests/test_gfhs_end_to_end_acceptance.py` (pins four tokens of `CRITICAL_RULES.md` at `L289-L297`
  and the word caps at `L139-L142` and `L164-L167`), `tests/test_slqr_receipt_coverage_and_scaffolder.py`
  (`SLQR-ST-01`, `L248-L270`), `tests/test_token_throttling_acceptance.py`,
  `tests/test_fpg_runner_personas.py`, `tests/test_trc_runner_and_acceptance.py`,
  `tests/test_urc_lifecycle_runner_review_config.py`, `tests/test_tto_external_review.py`,
  `tests/test_fpg_governance_text.py`, `tests/test_tto_docs_and_slimming.py`,
  `tests/test_workflow_anti_rationalization.py`,
  `skills/dev-implementation/resources/scripts/test_run_external_review.py`, and `scripts/verify.sh`
  sections 3, 4 and 7 (links, ToC anchors, methodology fidelity).
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: 100% of the changed runner branches and of the two new refusals.

### BDD SCENARIOS

Covers: G4T-HP-11, G4T-EC-11, G4T-ST-06, G4T-ST-07, G4T-ST-08, G4T-AR-06, G4T-AR-07, G4T-FR-06

```gherkin
Scenario: [G4T-HP-11] [Tier C - Integration] The lifecycle runner runs profile pr before review and profile epic once after convergence
Given a LifecycleRunner whose implementation stage is complete, a recording dispatcher that returns a passing gate4-verifier report for every brief, and a cross-model review that passes on round 1 after one metadata commit
When run() advances from the implementation stage to completion of Stage 3
Then the recorded gate4-verifier briefs are exactly two, the first containing "--profile pr --execute" and the second containing "--profile epic --execute"
And the review call is recorded between the two briefs and the final stage is "awaiting_finish"

Scenario: [G4T-EC-11] [Tier C - Integration] Only an epic receipt can be marked complete
Given a temporary git repository with a clean work tree and "build/quality/gate4_receipt.json" equal to {"status": "PASS", "profile": "pr", "repository_sha": <HEAD>}
When mark_gate4_complete_on_receipt(repo_root) runs
Then it returns {"status": "FAIL", "gate4_complete": false, "reason": "receipt_profile_not_epic"} and the receipt file is byte-identical

Scenario: [G4T-ST-06] [Tier C - Integration] Code review starts only on a SHA with a passing quality receipt
Given a temporary git repository with an epic directory "demo", a clean work tree, and a fake "claude" executable first on PATH that writes a marker file when invoked
When "run_external_review.py run" runs in code mode for epic "demo" with the claude CLI (a) with no receipt, (b) with a PASS "pr" receipt bound to another SHA, and (c) with a PASS "pr" receipt bound to HEAD
Then (a) and (b) exit 2 with stderr containing "quality receipt" and the marker file is absent
And (c) invokes the fake reviewer
And with one completed code round already recorded for "demo" and a new Fix commit at HEAD that has no receipt, the next run invokes the fake reviewer, because the receipt is required at round 1 entry only

Scenario: [G4T-ST-07] [Tier C - Integration] The Pre-Review Gate is a state update and Gate 4 is recorded once
Given the LifecycleRunner setup of G4T-HP-11 with sync_gate_ledger recorded
When run() advances from the implementation stage to completion of Stage 3
Then sync_gate_ledger is called for gate 4 exactly once, after the brief containing "--profile epic --execute"
And a state whose "last_verdict" starts with "Pre-Review Gate PASS (" is saved before the review call

Scenario: [G4T-ST-08] [Tier C - Integration] A passing pr run writes a pr receipt and never replaces or removes an epic receipt
Given a fixture repository with a clean work tree whose "pr" and "epic" profiles pass
When the runner runs with profile "pr"
Then "build/quality/gate4_receipt.json" has status "PASS", profile "pr", "repository_sha" equal to HEAD and "gate4_complete" false
And after a passing "epic" run on the same SHA, a further passing "pr" run leaves the receipt with profile "epic"
And with a capability changed to exit 1, a "pr" run leaves an existing "epic" receipt byte-identical and removes an existing "pr" receipt

Scenario: [G4T-AR-06] [Tier C - Integration] --no-receipt-check keeps standalone reviews possible
Given the repository of G4T-ST-06 with no receipt
When "run_external_review.py run" runs in code mode for epic "demo" with the claude CLI and "--no-receipt-check"
Then the fake reviewer is invoked

Scenario: [G4T-AR-07] [Tier C - Integration] Skills and rules state the new order within their size caps
Given "skills/dev-lifecycle/SKILL.md", "skills/dev-implementation/SKILL.md", "skills/cross-model-review/SKILL.md" and "rules/CRITICAL_RULES.md" of this checkout
When their text is read
Then each contains "Pre-Review Gate" and none contains "Gate 4 Local PASS"
And the three skill files contain "--profile pr", "rules/CRITICAL_RULES.md" is at most 8192 bytes and 1000 words, "skills/dev-lifecycle/SKILL.md" is at most 2500 words, and "skills/dev-implementation/SKILL.md" is at most 4500 words

Scenario: [G4T-FR-06] [Tier C - Integration] A failing Gate 4 after convergence does not finish the stage
Given the LifecycleRunner setup of G4T-HP-11 where every brief containing "--profile epic" returns verdict "FAIL"
When run() advances from the implementation stage
Then run() returns 1, the final stage is not "awaiting_finish", and sync_gate_ledger was never called for gate 4
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_pre_review_gate.py::test_g4t_ec_11_only_an_epic_receipt_can_be_marked_complete` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_pre_review_gate.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m unittest skills/dev-implementation/resources/scripts/test_run_external_review.py && env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short --maxfail=3 tests/test_lifecycle_runner.py tests/test_gfhs_fast_path_and_runner.py tests/test_gfhs_end_to_end_acceptance.py tests/test_slqr_receipt_coverage_and_scaffolder.py tests/test_token_throttling_acceptance.py tests/test_fpg_runner_personas.py tests/test_trc_runner_and_acceptance.py tests/test_urc_lifecycle_runner_review_config.py tests/test_tto_external_review.py tests/test_fpg_governance_text.py tests/test_tto_docs_and_slimming.py tests/test_workflow_anti_rationalization.py tests/test_g4t_fix_loop_granularity.py` | exit 0 | — |
| V4 | REGRESSION | `bash scripts/verify.sh --static-only` | exit 0; contains "PASS — safe to publish" | — |
| V5 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/dev-implementation/resources/scripts/run_external_review.py && ruff format --check skills/dev-lifecycle/resources/scripts/lifecycle_runner.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/dev-implementation/resources/scripts/run_external_review.py tests/test_token_throttling_acceptance.py tests/test_g4t_pre_review_gate.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py skills/dev-implementation/resources/scripts/run_external_review.py tests/test_token_throttling_acceptance.py tests/test_g4t_pre_review_gate.py --ignore-missing-imports --follow-imports=silent && python3 "$D3NEXUS_KIT/skills/doc_quality_check/resources/scripts/check_document.py" skills/dev-lifecycle/SKILL.md skills/dev-implementation/SKILL.md skills/cross-model-review/SKILL.md rules/CRITICAL_RULES.md skills/dev-lifecycle/references/governance-checklists.md skills/dev-lifecycle/references/orchestration-roles.md` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_pre_review_gate.py --junitxml=build/test-results/g4t_task_07.xml` | exit 0; results build/test-results/g4t_task_07.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` `L1385-L1394`)**: after `step_implementation()` succeeds and the stage is still
  `implementation`, `run()` calls `self.run_gate4()`, returns 1 when it fails, then sets
  `StageName.CROSS_MODEL_REVIEW` and saves state.
- **Source (`L3008-L3099`, `L3128-L3280`)**: `_build_gate4_verifier_prompt(attempt_num)` writes a
  brief whose step 5 is
  `verify_polyglot_registry.py .agents/quality/check_quality.json --profile epic --execute --base-ref <base>`
  when a quality registry exists; `run_gate4() -> tuple[bool, str]` dispatches a `gate4-verifier`
  per attempt, validates the report against the candidate SHA, and on success calls
  `self.sync_gate_ledger(4, ...)` (`L3215`) and marks the receipt complete.
- **Source (`L4083-L4101`)**: `_complete_post_review_gate4()` tries
  `_try_fast_path_gate4_rebind()` (which needs a complete `epic` receipt), else calls
  `self.run_gate4()`; either success sets `StageName.AWAITING_FINISH`.
- **Source (`skills/quality_check/resources/scripts/verify_polyglot_registry.py` `L966-L1061`)**: `mark_gate4_complete_on_receipt(repo_root, *, sha="", base_ref="")`
  returns `{"status": "FAIL", "gate4_complete": False, "reason": <reason>}` through `_fail` for a
  missing, corrupt or non-PASS receipt and for SHA mismatches; it does not look at `profile`.
- **Source (`skills/quality_check/resources/scripts/verify_polyglot_registry.py` `L2120-L2124`, `L2222-L2250`)**: `verify_polyglot_execution` touches
  `build/quality/gate4_receipt.json` only when `requested_profile in ("epic", "release")`: it
  writes the receipt on `PASS` and unlinks it otherwise. A `pr` run writes nothing and removes
  nothing; `tests/test_slqr_receipt_coverage_and_scaffolder.py` (`SLQR-ST-01`, `L248-L270`) pins
  that a failing `pr` or `scheduled` run leaves an existing `epic` receipt byte-identical.
- **Source (`skills/dev-implementation/resources/scripts/run_external_review.py` `L1831-L1842`)**: `_completed_rounds_count(root, epic_dir, kind)` counts the
  rounds whose metadata holds `- **Status**: completed`.
- **Source (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` `L4132-L4134`)**: `step_cross_model_review` runs `run_external_review.py run`
  with `subprocess.run(..., check=False)` and ignores its exit status before calling `triage`.
- **Source (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` `L451-L464`, `L3214-L3220`)**: `PipelineState` has `last_verdict: str | None`;
  on success `run_gate4` sets `self.state.last_commit_sha`, calls `self.sync_gate_ledger(4, ...)`
  and `self.save_state()`. There is no separate state-message helper.
- **Source (`tests/test_gfhs_end_to_end_acceptance.py` `L289-L297`)**: `rules/CRITICAL_RULES.md`
  must contain the literal tokens `after Gate 4 passes`,
  `Cross-model review must return to a full Gate 4 run`, `--mark-gate4-complete` and
  `--rebind-if-code-unchanged`.
- **Source (`skills/dev-implementation/resources/scripts/run_external_review.py` `L2007-L2168`, `L3291-L3336`)**: `run(args)` resolves the repository root,
  refuses a dirty tree with `commit or stash your changes before a review` (exit 2), then builds the
  bundle and calls the reviewer; `--kind` is one of `KINDS` with default `code`.
- **New contract — runner profile parameter**: `_build_gate4_verifier_prompt(attempt_num, profile="epic")`
  writes `--profile <profile> --execute`; `run_gate4(profile: str = "epic") -> tuple[bool, str]`
  passes it through. With `profile="pr"` the method keeps the SHA and clean-tree validation, does
  **not** call `sync_gate_ledger`, does **not** mark the receipt complete, and on success sets
  `self.state.last_commit_sha = candidate_sha` and
  `self.state.last_verdict = f"Pre-Review Gate PASS ({candidate_sha[:7]})"` before
  `self.save_state()`. With `profile="epic"` its behaviour is unchanged.
- **New contract — `pr` receipt** (`verify_polyglot_execution`): when `repo_root` is set and
  `requested_profile == "pr"`: on `PASS`, write the receipt with the same fields as today plus
  `"profile": "pr"` and `"gate4_complete": False`, unless the existing receipt parses, has
  `status == "PASS"`, a `profile` of `epic` or `release` and the same `repository_sha`, in which
  case it is left untouched; on any other status, unlink the receipt only when the existing receipt
  parses and has `profile == "pr"`. The blocked-registry branch at `L2120-L2124` follows the same
  `pr` rule. Behaviour for `epic`, `release` and `scheduled` is unchanged.
- **New contract — order in `run()`**: the call at `L1390` becomes `self.run_gate4(profile="pr")`.
  `_complete_post_review_gate4()` is unchanged: after a `pr`-only pre-review there is no complete
  `epic` receipt, so the fast path declines and the full `epic` run executes once. When that run
  fails, `run()` returns 1 as today and the stage does not become `awaiting_finish`.
- **New contract — receipt profile**: in `mark_gate4_complete_on_receipt`, directly after the
  `receipt_status_not_pass` check, return `_fail("receipt_profile_not_epic")` unless
  `receipt.get("profile") == "epic"`. The receipt file is not modified on any failure path.
- **New contract — review precondition**: add `--no-receipt-check` (`action="store_true"`) to the
  `run` parser. In `run(args)`, after the clean-tree check and only when `args.kind == "code"`,
  `args.epic_dir` is set, `.agents/quality/check_quality.json` exists, the flag is absent and
  `_completed_rounds_count(root, args.epic_dir, "code") == 0` (round 1 entry, `[SE-15]`): read
  `build/quality/gate4_receipt.json` and exit 2 with
  `no passing quality receipt for HEAD (run the pr or epic profile first, or pass --no-receipt-check)`
  on stderr unless it parses, has `status == "PASS"`, `profile in ("pr", "epic")` and
  `repository_sha` equal to `git rev-parse HEAD`. No reviewer process and no round record may be
  created before this check.
- **New contract — runner checks the review exit status**: in `step_cross_model_review`, when the
  `run` subprocess at `L4132-L4134` exits non-zero and the number of recorded code rounds did not
  grow, set `self.state.last_error` to the last non-empty stderr line, save state and return
  `False` instead of re-triaging the previous round.
- **New contract — existing acceptance test**: in `tests/test_token_throttling_acceptance.py`, add `"--no-receipt-check"` to the
  `run_external_review.py run --kind code` argument list at `L667-L680`; that fixture reviews
  before any quality run. No other line of the file changes.
- **New contract — documents** (all four must contain `Pre-Review Gate`; none may contain
  `Gate 4 Local PASS`):
  - `skills/dev-lifecycle/SKILL.md`: Stage 3 sequence and the Automated Review Pipeline heading and
    step 1 describe Pre-Review Gate (`audit_epic.py`, traceability, `--profile pr`), then review,
    then Gate 4 with `--profile epic` and `--mark-gate4-complete`; the Red Flag about reusing a
    Gate 4 PASS stays; the file stays at or below 2500 words.
  - `skills/dev-implementation/SKILL.md`: Phase 4 names the two runs and their commands
    (`--profile pr` before review, `--profile epic` after convergence); stays at or below 4500
    words.
  - `skills/cross-model-review/SKILL.md`: In-Lifecycle Mode starts after Pre-Review Gate PASS and
    names `--profile pr` and `--no-receipt-check`.
  - `rules/CRITICAL_RULES.md` section 5 item 2: review starts after the Pre-Review Gate (profile
    `pr`) passes; Gate 4 (profile `epic`, `--mark-gate4-complete`) runs once after convergence.
    The reworded item keeps the four literal tokens pinned by
    `tests/test_gfhs_end_to_end_acceptance.py` and stays at or below 8192 bytes and 1000 words by
    shortening the existing sentence, not by removing a rule.
  - `governance-checklists.md` and `orchestration-roles.md`: replace "Gate 4 before review" wording
    with the two-run order and state that the `gate4-verifier` runs both.
- **New contract — tests**: each docstring starts with its bracketed scenario ID. Runner scenarios
  build a `LifecycleRunner` over a temporary repository the way
  `tests/test_gfhs_fast_path_and_runner.py` does, replace `_dispatch_persona` with a recorder that
  returns a passing or failing verifier report, replace `step_cross_model_review`'s reviewer call
  with a stub, and record `sync_gate_ledger` calls. `G4T-ST-06` and `G4T-AR-06` run
  `run_external_review.py` as a subprocess with a fake `claude` executable first on `PATH`.

## Definition of Done

- [x] The runner issues one `--profile pr` brief before review and one `--profile epic` brief after convergence, and records Gate 4 once (V2, V6) — exit 0, 16 passed
- [x] A failing `epic` run after convergence leaves the stage unfinished and unrecorded (V2, V6) — exit 0, 16 passed
- [x] `mark_gate4_complete_on_receipt` refuses a `pr` receipt without modifying it (V2, V6) — exit 0, 16 passed
- [x] A passing `pr` run writes a `pr` receipt and never replaces or removes an `epic` receipt (V2, V3, V6) — exit 0, 16 passed; V3 exit 0
- [x] At round 1 entry code review refuses a SHA without a passing `pr` or `epic` receipt, later rounds are not checked, and `--no-receipt-check` bypasses (V2, V6) — exit 0, 16 passed
- [x] The three skills and `CRITICAL_RULES.md` state the new order within their size caps (V2, V4, V6) — exit 0, 16 passed; verify.sh --static-only exit 0
- [x] All eight assigned scenarios pass with JUnit XML at `build/test-results/g4t_task_07.xml` (V6) — exit 0, 16 passed
- [x] Runner, review, governance-text and Task 02 suites pass (V3) — exit 0, 74 unittest OK, 215 passed
- [x] `ruff`, `ruff format --check`, `mypy` and `check_document.py` pass for the Allowed files (V5) — exit 0

## Dependencies & Blockers

- Blocked by [Task 01](../../epic/gate4_throughput/task_01_restore_green_baseline.md) (`tests/test_token_throttling_acceptance.py`), [Task 02](../../epic/gate4_throughput/task_02_fix_loop_granularity.md) (`run_external_review.py`, `governance-checklists.md`) and [Task 06](../../epic/gate4_throughput/task_06_capability_cache.md) (`verify_polyglot_registry.py`).

## References & Rollback

- Reference HLD: [gate4_throughput.md](../../epic/gate4_throughput/gate4_throughput.md)
- Rollback: revert `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, `skills/quality_check/resources/scripts/verify_polyglot_registry.py`, `skills/dev-implementation/resources/scripts/run_external_review.py`, `tests/test_token_throttling_acceptance.py` and the six documents, delete `tests/test_g4t_pre_review_gate.py`.
