---
id: "task_02_external_review_delta_needs_sandbox_and_dirty"
status: "done"
priority: "high"
assignee: null
epic: "obs_batch3_code_fixes"
dueDate: null
created: "2026-12-29T08:35:00+07:00"
modified: "2026-12-29T02:12:58Z"
completedAt: "2026-12-29T02:12:58Z"
labels: ["security", "review-runner", "sandbox"]
order: "02"
review_tier: "full"
---

# Task 02: External Review Delta, Needs, Sandbox and Dirty Guidance

## Epic Reference

- **HLD**: [obs_batch3_code_fixes.md](../../epic/obs_batch3_code_fixes/obs_batch3_code_fixes.md)
- **Source Spec**: [2026-12-28-obs-batch3-code-fixes-design.md](../../epic/obs_batch3_code_fixes/2026-12-28-obs-batch3-code-fixes-design.md)
- **BDD Suite**: [bdd_scenarios.md](../../epic/obs_batch3_code_fixes/bdd_scenarios.md)
- **Observations**: `#2624`, `#2625`, `#2592`, `#2539`

## Requirement Analysis

1. **`#2624` — Preserve Round 1 findings/decisions when diff exceeds `--diff-limit`:**
   - Update `_precompute_delta_inputs` / `delta_round_context` in `run_external_review.py`: when `diff` is non-empty and `len(diff.splitlines()) > diff_limit`, retain the Round 1 findings table, decisions, and shared-context ledgers; omit only the inline diff payload, emit the runnable `git diff` command instead, print a `stderr` warning, and record `- **Scope**: full (diff over the limit)` in round metadata.
   - Add one concise rule to `skills/principal-review/SKILL.md` and `skills/cross-model-review/SKILL.md` stating that a Round 2 record without `Scope: delta` does not confirm repair of prior findings.
2. **`#2625` — Require `Needs` only for executed pre-check commands (exclude `MEASURE` and unexecuted task rows):**
   - Update `_collect_required_task_needs` (`run_external_review.py:2915-2950`) to skip `row.phase == "MEASURE"` AND require task `Needs` only for verification rows whose commands/targets overlap the HLD `Integration results:` commands actually executed by `collect_facts()` (`~L3033`), so env vars belonging solely to `MEASURE` or unexecuted `RED`-only task rows do not block review pre-checks.
3. **`#2592` — Strip `NODE_OPTIONS` preload/loader flags in sandboxed reviewers & print stderr tail:**
   - In `scripts/reviewer_sandbox.py:clean_environment`, strip `--require`, `-r`, `--import`, `--loader`, and `--experimental-loader` entries (both `--flag value` and `--flag=value` forms) from `NODE_OPTIONS` while keeping safe flags like `--max-old-space-size=...` (or omitting `NODE_OPTIONS` when empty). Caller and pre-check `NODE_OPTIONS` remain unchanged.
   - In `run_external_review.py`, when a reviewer fails without a valid verdict (`bad_review`), print the redacted trailing stderr lines alongside the error message.
4. **`#2539` — Actionable linked-worktree guidance on shared dirty checkout:**
   - Keep the exact refusal prefix `"commit or stash your changes before a review:"` in `run_external_review.py:7920-7927` (pinned by `tests/test_erif_runner_isolation_and_preflight_integration.py:1660`) and append a recovery hint explaining how to run from a clean linked worktree at `HEAD` when dirty files belong to another session.
   - Document the shared-checkout linked-worktree procedure in `skills/principal-review/SKILL.md` and `skills/dev-lifecycle/references/principal-review.md` (do NOT add words to `skills/dev-lifecycle/SKILL.md`, which is at `2495/2495` words).

## Impact Analysis & Blast Radius

- `skills/dev-implementation/resources/scripts/run_external_review.py` (L2915-L2950: `_collect_required_task_needs`; L4570-L4585 & L5635-L5665: failed attempt stderr tail; L7173-L7340: `_precompute_delta_inputs` / `delta_round_context`; L7918-L7930: dirty refusal)
- `scripts/reviewer_sandbox.py` (L172-L240: `clean_environment`, `sandboxed`)
- `skills/principal-review/SKILL.md` (add `#2624` Scope rule & `#2539` shared-checkout linked-worktree guidance; current 1996 words)
- `skills/cross-model-review/SKILL.md` (add `#2624` Scope rule; current 2803 words)
- `skills/dev-lifecycle/references/principal-review.md` (add `#2539` shared-checkout pointer)
- Downstream regression suites: `skills/dev-implementation/resources/scripts/test_run_external_review.py`, `tests/test_erif_runner_isolation_and_preflight_integration.py`.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `scripts/reviewer_sandbox.py`
- `skills/principal-review/SKILL.md`
- `skills/cross-model-review/SKILL.md`
- `skills/dev-lifecycle/references/principal-review.md`
- `tests/test_ob3_review_runner_integration.py` (new)

Read-only context:
- `skills/dev-implementation/resources/scripts/test_run_external_review.py`
- `tests/test_erif_runner_isolation_and_preflight_integration.py`

## Decisions Already Made

- **Source (`run_external_review.py:7270`)**: Currently returns `None` when `not diff or len(diff.splitlines()) > diff_limit`. Only `not diff` should return `None`; when `len(diff.splitlines()) > diff_limit`, return delta inputs with an explicit `diff_over_limit=True` marker (and the exact `git diff` command string) so `delta_round_context` preserves the Round 1 findings/decisions table, warns on `stderr`, and sets metadata `Scope` to `"full (diff over the limit)"`.
- **Source (`run_external_review.py:2915-2950,3033`)**: Collect `Needs` only from non-`MEASURE`, non-`C2` task rows whose command or test target matches an executed non-live HLD `Integration results:` spec (plus any non-live spec's own `s.needs`), so `MEASURE` and unexecuted `RED`-only variables never fail pre-checks.
- **Source (`scripts/reviewer_sandbox.py:172-187`)**: Strip `--require`, `-r`, `--import`, `--loader`, and `--experimental-loader` (both separate and `=` forms) from `NODE_OPTIONS` using `shlex.split` (falling back safely on malformed quoting by omitting `NODE_OPTIONS`) inside `clean_environment(env, cli)`.
- **Source (`run_external_review.py:7920-7927`)**: Preserve `"commit or stash your changes before a review:"` verbatim on line 1; append `"If those changes belong to another session, run the review from a clean linked worktree at HEAD (git worktree add <path> --detach HEAD)."` below the file list.

### BDD SCENARIOS

Covers: OB3-HP-02, OB3-EC-02, OB3-ST-01, OB3-FR-01

```gherkin
Scenario: [OB3-HP-02] [Tier C - Integration] Round 2 review above diff-limit preserves Round 1 findings and skips unexecuted task row Needs
  Given an epic with a completed Round 1 review record containing findings and decisions and a Round 2 revision diff exceeding --diff-limit
  When run_external_review.py builds the Round 2 prompt and collects pre-check Needs for tasks containing MEASURE or unexecuted RED-only rows
  Then the Round 2 prompt retains the Round 1 findings table and decisions, prints a warning, includes the git diff command, and records Scope: full (diff over the limit)
  And _collect_required_task_needs omits env variables referenced only by MEASURE rows or unexecuted task rows not invoked by HLD Integration results

Scenario: [OB3-EC-02] [Tier C - Integration] Reviewer sandbox strips NODE_OPTIONS preload and loader aliases while preserving safe flags and caller pre-check env
  Given a caller environment with NODE_OPTIONS="--require /tmp/scratch/preload.cjs --experimental-loader=/tmp/scratch/ldr.mjs --max-old-space-size=4096"
  When reviewer_sandbox.clean_environment prepares the environment for a sandboxed Node reviewer
  Then --require, -r, --import, --loader, and --experimental-loader entries (separate and equals forms) are removed while --max-old-space-size=4096 remains
  And when NODE_OPTIONS contains only preload or loader flags NODE_OPTIONS is omitted from the reviewer environment

Scenario: [OB3-ST-01] [Tier C - Integration] Shared dirty checkout refusal names linked worktree recovery while preserving existing refusal prefix
  Given a git checkout containing an uncommitted non-bookkeeping file from another session
  When run_external_review.py run --kind principal executes on that checkout
  Then it exits 2 with stderr starting with "commit or stash your changes before a review:"
  And stderr includes actionable linked-worktree recovery guidance pointing to a clean linked worktree at HEAD

Scenario: [OB3-FR-01] [Tier C - Integration] Failed reviewer CLI without valid verdict surfaces redacted trailing stderr lines
  Given an external reviewer CLI that exits non-zero with EPERM or ACP initialize failed on stderr and no Verdict line
  When run_external_review.py reports the failed attempt
  Then the runner prints the redacted trailing stderr lines directly beside the non-zero exit error message
```

## Verification

| ID | Phase | Command | Expect | Needs |
|---|---|---|---|---|
| V1 | RED | `python3 -m pytest -q --tb=short tests/test_ob3_review_runner_integration.py::test_ob3_hp_02_delta_over_limit_and_measure_needs` | exit 1; contains "FAILED" | — |
| V2 | RED | `python3 -m pytest -q --tb=short tests/test_ob3_review_runner_integration.py::test_ob3_ec_02_sandbox_strips_node_options_preload` | exit 1; contains "FAILED" | — |
| V3 | RED | `python3 -m pytest -q --tb=short tests/test_ob3_review_runner_integration.py::test_ob3_st_01_dirty_checkout_linked_worktree_hint` | exit 1; contains "FAILED" | — |
| V4 | RED | `python3 -m pytest -q --tb=short tests/test_ob3_review_runner_integration.py::test_ob3_fr_01_failed_reviewer_stderr_tail` | exit 1; contains "FAILED" | — |
| V5 | GREEN | `python3 -m pytest -q --tb=short tests/test_ob3_review_runner_integration.py` | exit 0; contains "passed" | — |
| V6 | REGRESSION | `python3 -m pytest -q --tb=short skills/dev-implementation/resources/scripts/test_run_external_review.py tests/test_erif_runner_isolation_and_preflight_integration.py` | exit 0; contains "passed" | — |
| V7 | TIER-B | `ruff format --check skills/dev-implementation/resources/scripts/run_external_review.py scripts/reviewer_sandbox.py tests/test_ob3_review_runner_integration.py && ruff check skills/dev-implementation/resources/scripts/run_external_review.py scripts/reviewer_sandbox.py tests/test_ob3_review_runner_integration.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/web-quality-check/resources/scripts/run_safe_node_test.py skills/web-quality-check/resources/scripts/check_test_memory_hygiene.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py skills/dev-implementation/resources/scripts/run_external_review.py scripts/reviewer_sandbox.py tests/test_ob3_review_runner_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V8 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ob3_review_runner_integration.py --junitxml=build/test-results/task_02_ob3.xml` | exit 0; results build/test-results/task_02_ob3.xml | — |

## Stop and Report If

- Any file outside `Allowed files` needs to be edited to make tests pass.
- Any pre-existing test in `test_run_external_review.py` or `test_erif_runner_isolation_and_preflight_integration.py` fails due to a changed string prefix.
- `skills/dev-lifecycle/SKILL.md` would need words added (forbidden at 2495/2495 cap).
- Redacted stderr tail leaks a host profile name or secret token.
- Verification requires weakening an existing assertion.

## Dependencies & Blockers

- Blocked by: None (Wave 1, parallel with Task 01)

## Definition of Done

- [x] `_precompute_delta_inputs` / `delta_round_context` retain Round 1 findings/decisions above `--diff-limit` with warning, git diff command, and `Scope: full (diff over the limit)` (V1, V5, V8) — V1 RED exit 1 ("FAILED"), V5 exit 0 (4 passed), V8 exit 0 (4 passed, `build/test-results/task_02_ob3.xml`)
- [x] `_collect_required_task_needs` skips `MEASURE` rows (V1, V5, V8) — V1 RED exit 1 ("FAILED"), V5 exit 0 (4 passed), V8 exit 0 (4 passed)
- [x] `reviewer_sandbox.clean_environment` strips `NODE_OPTIONS` preload flags and `run_external_review.py` prints redacted stderr tail on failed attempts (V2, V4, V5, V8) — V2/V4 RED exit 1 ("FAILED"), V5 exit 0 (4 passed), V8 exit 0 (4 passed)
- [x] Dirty refusal preserves exact prefix and adds clean linked-worktree guidance, reflected in `principal-review` and `dev-lifecycle/references/principal-review.md` (V3, V5, V6, V8) — V3 RED exit 1 ("FAILED"), V5 exit 0 (4 passed), V6 exit 0 (92 passed, 3 subtests passed), V8 exit 0 (4 passed)
- [x] Regression suites and TIER-B ruff checks pass cleanly (V6, V7) — V6 exit 0 (92 passed, 3 subtests passed), V7 exit 0 (3 files already formatted; ruff check all passed; mypy 16 source files clean)
- [ ] Human review of Batch 3 code fixes completes (Gate 5)
