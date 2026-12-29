# Worker Execution Rules

Read when: you are a Role 2.3 `task-implementer`, or you dispatch one, and need the test-health rules, the Tri-Persona model, the anti-rationalization table or the reaction to a dispatch result.

## Mechanical Verification vs. LLM Review & Tiered Execution

- **Mandatory Per-Task Mechanical Verification (Role 2.3 Programmer)**: For **every task**, the Programmer must execute and pass the entire `Verification` table (`RED -> GREEN -> REGRESSION -> TIER-B -> TIER-C`):
  1. `RED`: Exact node ID failing for the expected reason before production code changes. For a new symbol in any language, first add a stub that compiles and returns a wrong value, so that the test fails by its own assertion. The value is neutral and one that no scenario expects; the stub never raises. Make one attempt at the stub, or none when the task says that no stub is planned. If the row is `FAIL` only because the output lacks the assertion keyword, although the test failed at its own `assert`, give that `assert` a message and run the row again. If the row is still `FAIL` because the build failed or the keyword is missing, return `BLOCKED` and name the row; never change the table. A hard-coded failure (`pytest.fail`, `assert False`), a run without tests and a refused database connection are not a RED. After the `(Vn)` reference of the Definition of Done item that covers the scenario, behind a dash as in step 6 (never as a new item), note each scenario that failed at load or at a missing symbol with the reason why it would fail without the change, and each new test that passed against the stub. Run mutants only in the cases of [The Mutation Check](../../test-driven-development/writing-good-tests.md#the-mutation-check). Exit 126 or 127 means the command could not run: the row is `FAIL` with reason `command could not run (exit <n>)`, never a valid RED.
  2. `GREEN`: New/updated unit tests for the task pass.
  3. `REGRESSION`: Full test suite of the touched module and all *Downstream Callers* from `## Impact Analysis & Blast Radius` pass (never run only the newly created unit test file).
  4. `TIER-B`: Lint/format (`ruff check`, `ruff format --check` or stack equivalent) and strict type-check (`mypy --strict` or stack equivalent) across **all** `Allowed files` (both production and new/modified test files), plus `lint-imports` / contract checks when touching cross-module imports or contracts.
  5. `TIER-C`: Integration / BDD scenario tests writing fresh report artifacts (`results <path>`).
  6. **Definition of Done Lock**: After `run_task_checks.py verify` passes, tick every non-`(Gate 5)` `- [ ]` checkbox in `## Definition of Done` to `- [x]` and append a brief mechanical result note after the `(Vn)` reference (e.g. `- [x] Criterion (V2, V3) — exit 0, 42 passed`). `(Gate 5)` items remain unchecked through Stage 3 and surface at Phase 4.1 via `audit_epic.py`. Updating frontmatter to `status: "done"` (or setting `completedAt`) is strictly forbidden while any non-`(Gate 5)` `- [ ]` remains.
  7. **Verdict line**: The last stdout line of `run_task_checks.py red`, `measure` and `verify` is `TASK_CHECKS: mode=<mode> result=<PASS|FAIL> passed=<n> failed=<n> blocked=<n> failing=<ids|none>`, directly under the unchanged `Result:` and `Evidence:` lines. Quote it verbatim in your summary; never restate it from memory.
- **Selective LLM / Cross-Model Review**: LLM review (`task-reviewer` Role 2.1) is skipped on small, purely mechanical tasks to avoid bottlenecks, and runs only at semantic/architectural boundaries or on high-risk tasks (`review_tier: "full"`, `security`/`architecture`/`concurrency`/`contract` labels, or `> 2` non-test modules changed), followed by epic-wide `/cross-model-review` after local Gate 4 passes.

## Pre-Existing Tests: Stop and Report

A test that exists at the merge base is locked ([definition](gate4-semantic-integrity.md#existing-test-lock)). When your change needs one to change and the task has no `(amend)` bullet for that file in `Allowed files`, stop: an implementer returns `"status": "BLOCKED"` and a review-fixer returns `BLOCKED`, each naming the path and the reason in `deviations_from_task` or `failures`.
- **Never** edit the test, weaken an assertion, delete it or add a skip marker to get a pass. The SCOPE row of `run_task_checks.py verify` reports `existing test modified without (amend): <path>`, and the Gate 4 audit fails on an unauthorised change even when no SCOPE row ran.
- **Only Role 2.1** adds the `(amend)` bullet, through the fix-planner or epic-update path. The order is fixed: the fixer stops, Role 2.1 writes the bullet and its reason, the Orchestrator commits it, and only then does a fixer start. The audit prints the changed base lines of each amended test beside the reason.
- Adding a new test file, or appending new lines to an existing one, is not a modification. A test file created `(new)` by a completed predecessor task in the same epic is exempted from `(amend)` when explicitly listed in the current task's `Allowed files` (pre-epic tests at the merge base remain locked).
- **Protected-path hygiene (`audit_protected` / `V3`)**: Never edit protected paths (`.agents/quality/**`, `bdd_scenarios.md`, or tracked scripts invoked by `V1`–`V5` verification rows) when adding bugfix or regression tests — place new regression tests in a dedicated non-protected test file or report `BLOCKED` for Role 2.1 authorization.

## Test Assertion Health, Anti-Bloat & Tiered Execution

Never assert only inside `if path.exists()`; always assert `found > 0`. Enforce:
- **Mandatory Parametrization**: Never copy-paste `def test_*` functions across input variations; consolidate into `@pytest.mark.parametrize` (or table tests).
- **No Trivial Boilerplate Tests**: Ban tests asserting only Python language features, Pydantic defaults, or trivial getters/setters; verify distinct Spec/HLD contracts.
- **Unique Scenario ID Tagging**: Tag each BDD scenario ID (`[<EPIC>-<DIM>-<NN>]`) on **exactly one** test case; duplicate scenario ID hits across multiple tests fail `check_bdd_traceability.py`.
- **Runtime Construction of Fake Key Values in Tests**: Never write literal secret/API-key patterns (such as provider-prefixed live API keys, personal access tokens, or cloud access-key prefixes) directly in test files — build synthetic test tokens dynamically at runtime (for example `"-".join(["key", "test", "0000"])`) so `finalize-slot` security scans and repo secret scanners never block a merge or leak false-positive literals into branch history.
- **No Hardcoded Contract Snapshot Literals**: Never write a `sha256:` contract snapshot digest as a literal in a test. Read it at run time from `.agents/contract_sync.json`, so that a legitimate contract bump does not break the suite. `sync_contracts.py` prints `WARNING: WATERMARK_PINNING_TESTS_DETECTED` for tests that pin one.
- **Fixture Scope & Timing Discipline**: Read-only fixtures (JSON snapshots, AST trees, mock servers, headless browsers) MUST use `scope="module"` or `scope="session"`, never `scope="function"`. Warm up JIT, lazy-import, or first-compile paths before timing/latency assertions (especially under coverage instrumentation). When testing module-loader or entry-point seams, remember that import hooks and CLI runners can raise `BaseException` subclasses (e.g. `SystemExit`, `KeyboardInterrupt`) rather than only `Exception`.
- **Tier 1 (Task & Fix Rounds)**: Static checks (`TIER-B`) + stack-mapped scoped tests from the 6-stack table below; never run `Tier C2` E2E or repo-wide suites in a fix round. **Tier 2 (Pre-Gate)**: Scoped non-E2E regression suite (e.g., Python `uv run pytest --ignore=tests/e2e -m "not slow and not acceptance and not live_llm" -n auto --dist loadscope --timeout=30 -q --tb=short`, or the project's non-E2E workspace unit + Tier C1 suite). **Tier 3 (Final Gate Convergence Only)**: Tier 2 + `Needs:`-gated Tier C2 suites (`tests/e2e`, device/simulator harnesses) + `audit_epic.py` / `@quality_check` (including portable dual-floor diff-coverage via `{skills_dir}/quality_check/resources/scripts/check_diff_coverage.py`).

## 6-Stack Platform-Mapped Commands & Tier C1 vs. Tier C2 Discipline

All 6 stacks resolve their static gates, slot mounts, suffix-scoped triage surfaces, and Tier C rules through [`_stack_lifecycle_registry.py`](../resources/scripts/_stack_lifecycle_registry.py) (`TierBContractAdapter`, `PoolWorkspaceStrategy`, `TriageSurfaceRegistry`, `TierCTaxonomy`). Prefer commands from `.agents/quality/<stack>-quality.json` when present.

| Stack | Tier 1 Scoped Task / Review-Fixer Tests | Tier B Static Gate (All `Allowed files`) | Tier C1 Mandatory Host/VM Integration (`< 5s`) | Tier C2 Heavy E2E (`# tier: C2`, `Needs:`-Gated) |
| :--- | :--- | :--- | :--- | :--- |
| **Python** | `uv run pytest <changed_test_files> -n auto --timeout=30 -q --tb=short` | `ruff check`, `ruff format --check`, `mypy --strict` (+ `lint-imports` on boundary edits) | `python3 -m pytest -q --tb=short --maxfail=3 tests/integration/ --junitxml=<path>` | `python3 -m pytest -q --tb=short --maxfail=3 tests/e2e/ --junitxml=<path> # tier: C2` (`Needs: DOCKER_LIVE`) |
| **Flutter** | `fvm flutter test <changed_test_files>` | `fvm dart format --output=none --set-exit-if-changed <allowed_dart_files> && fvm dart analyze --fatal-infos <allowed_dart_files>` (+ boundary check on `domain/` or `pubspec.yaml`) | `fvm flutter test test/integration/<feature>_integration_test.dart --file-reporter json:<path>` | `fvm flutter test integration_test/<flow>_test.dart --file-reporter json:<path> # tier: C2` (`Needs: FLUTTER_DEVICE`) |
| **Rust** | `cargo test -p <crate> <filter>` | `cargo fmt --check && cargo clippy --all-targets -- -D warnings` (+ `xtask check-architecture` on `Cargo.toml` / domain edits) | `cargo nextest run -p <crate> --test '*' --profile ci` | `cargo nextest run --test e2e --profile ci # tier: C2` (`Needs: RUST_LIVE_ENV`) |
| **Web** | `npx --no-install vitest run <changed_test_files>` | `npx --no-install eslint <allowed_files> && npx --no-install tsc --noEmit` | `npx --no-install vitest run tests/integration/<feature>.test.ts --reporter=junit --outputFile=<path>` | `env PLAYWRIGHT_JUNIT_OUTPUT_FILE=<path> npx --no-install playwright test tests/e2e/<spec>.spec.ts --reporter=junit # tier: C2` (`Needs: PLAYWRIGHT_BROWSER`) |
| **Android** | `./gradlew :<module>:testDebugUnitTest --tests '*<TestClass>'` | `./gradlew spotlessCheck detekt` (+ `:konsist-test:test apiCheck` on domain/Gradle edits) | `./gradlew :app:testDebugUnitTest --tests '*FlowTest'` (JVM / Robolectric) | `./gradlew :app:connectedDebugAndroidTest # tier: C2` (`Needs: ANDROID_EMULATOR`) |
| **iOS** | `swift test --package-path <Pkg> --filter <TestSuite>` | `swiftformat --lint <allowed_files> && swiftlint lint --strict <allowed_files>` (+ `ArchTests` on `Package.swift` / domain edits) | `swift test --package-path <Pkg> --filter <Feature>FlowTests --xunit-output <path>` | `xcodebuild test -scheme <Scheme> -destination <Dest> # tier: C2` (`Needs: IOS_SIMULATOR`) |

- **Tier C1 (Mandatory per task)**: Runs deterministically in `< 5s` on the host/VM with real DI, wire fixtures, and in-memory persistence; never requires a device, simulator, or live browser.
- **Tier C2 (`# tier: C2` + `Needs:`)**: Any `TIER-C` command that launches a simulator, emulator, physical device, or Playwright browser MUST end with `# tier: C2` and declare its `Needs:` variable in the table and HLD `## Verification Environment` (enforced by `TierCTaxonomy`). Before launching a live-backend or device Tier C2 suite, preflight reachability of the configured backend/server URL (fail fast with an explicit setup error instead of timing out); never rely on unbounded `pumpAndSettle` or infinite settle waits on animated screens, and bound every device/E2E invocation with an explicit per-run timeout.
- **Compact CLI Output**: `check_task_contract.py`, `check_diff_coverage.py`, and stack quality validators emit a single-line `PASS` summary by default (`--verbose` / `--json` opt-in for full diagnostics).

## Waiting on Background Commands

For any long command a worker runs in the background:
- **Wait for the event**: wait for the process to exit (the harness's background-task completion, `wait <pid>`, or a loop on `kill -0 <pid>`), read the exit code, then read the log. When the process was started in another shell, have its command write the exit code to a file and read that file.
- **No text-only waits**: never wait on a pattern over the log text alone; a tool's final line changes with its flags (`pytest -q` prints no `=====` border).
- **Unavoidable pattern wait**: pair it with a liveness check of the process and a deadline.
- **Interim status reporting**: Any progress count, pass count, or metric reported while a batch, worker, or test suite is still executing MUST be labelled `unconfirmed (in-flight)` until final process exit and receipt verification.

## State-Changing Shell Sequences

For any multi-step state-changing shell sequence (git add/commit chains, pool transitions, worktree mutations, or multi-file refactors):
- Prefer a short `#!/usr/bin/env bash` script with `set -euo pipefail` (or explicit `if ...; then` guards) rather than relying on interactive `zsh` behavior (`SH_WORD_SPLIT` is off in zsh, and `set -e` does not abort failing branches inside `&&`/`||` lists, which can let a subsequent `git commit` run on partial state).
- Never chain `cmd1 && cmd2 || cmd3 && git commit ...`; separate state verification from commit commands, and wrap intentionally non-fatal cleanup commands explicitly in `(cmd || true)`.

## Process Safety, Clean-Tree Hygiene & Pool Recovery

- **NO PATTERN-KILL RULE**: Bound long or flaky subprocesses with `timeout <s> <cmd>` or terminate only an exact recorded `$!` PID (`kill -TERM "$pid"`). NEVER invoke `pkill`, `killall`, or `ps | grep | kill` — pattern kills can terminate your own worker shell (`self_kill_suspected`) or sibling pool slots.
- **Pre-Gate Clean-Tree Hygiene (`.vscode/settings.json`)**: Before running pre-gate or completion checks, inspect `git status --porcelain`; if `.vscode/settings.json` was dirtied as an incidental IDE/window-title side effect during the run, restore it via `git checkout -- .vscode/settings.json`.
- **Hub vs. Satellite `shared-contracts/`**: In Satellite Mode (`shared-contracts/` is a symlink), all paths under `shared-contracts/` are strictly read-only. In Hub Mode (`shared-contracts/` is a physical non-symlink directory), Role 2.3 may edit paths under `shared-contracts/` only when explicitly listed in the active task's `Allowed files`.
- **Contract Acknowledgement (Phase 4)**: The final task that runs `sync_contracts.py ack` lists `.agents/contract_sync.json` in its `Allowed files`; without it the acknowledgement is a change outside the task's scope.
- **Gated Heavy-Run Concurrency Check**: Before a heavy run (`cargo`, `rustc`, Playwright, a full Gradle build), the check for other heavy processes must gate the launch: run it as its own read-first step, or as an `if` guard that exits before the run starts. Never `;`-chain the check beside the run, because the run then starts whatever the check printed. Record the base SHA (`git rev-parse <base>`) when the gate starts and compare it at the end; when it moved, report `base moved during run` instead of a result. A short quiet-wait recipe:
  ```bash
  deadline=$((SECONDS + 300))
  while pgrep -x cargo >/dev/null || pgrep -x rustc >/dev/null; do
    if [ "$SECONDS" -ge "$deadline" ]; then echo "host busy"; exit 1; fi
    sleep 5
  done
  ```
- **Pool Recovery (`--resume-merge`, `status=failed`, `sweep-observations`)**:
  - When a `finalize-slot` run crashes before or after `git merge`, re-run `manage_worker_pool.py finalize-slot ... --resume-merge` to finish merging (if still ahead), flush deduplicated Pass 1 + Pass 2 observations from the crash-safe `.devtool/state/pool_review_state/` journal into `review_audit_notes.jsonl`, and reset the slot idempotently.
  - Failed tasks emit `sync --status failed --no-reset`; dirty or unmerged `failed` slots are guarded against destructive resets (`SLOT_PRESERVED_FAILED`) until inspected or explicitly cleared with `--force-reset`. `--force-reset` saves the work first ([Saved work](#reacting-to-a-dispatch-result)).
  - Before Gate 4/5, sweep every logged task review observation via `manage_worker_pool.py sweep-observations --epic-dir <epic_dir> --list` and `--record <note_id> --disposition <FIX_NOW|DEFER|DISMISS> --rationale "<text>" [--ref <sha>]` (`DEFER` is refused on fail-open verification findings; `audit_epic.py` flags unswept observations via `HUMAN_READ_REQUIRED: yes reasons=unswept-task-observations`).
  - With `sweep-observations`, list the commits outside tasks first (`git log --format='%h %s' <merge-base>..HEAD`, leaving out the task commits) and read their subjects against the notes before you record `FIX_NOW`, `DEFER` or `DISMISS`, so that an item a later commit already fixed is not reported as open.

## Reacting to a Dispatch Result

`dev_config.py dispatch` and `dispatch-wave` print the `status` of each worker; a run that did not succeed exits `1` (`2` for quota). Read `status`, then `reason`, then `scope` and `scope_note`, and never judge a worker by its exit code alone.

- **`auth_expired`** (exit `1`, OAuth/CLI login expired on `stdout` or `stderr`): stop immediately with no automatic retry or rotation and run the login command hint in `reason` (e.g., `claude auth login`, `codex login`, `kiro-cli login`, or `agy auth`). Checkpoint `model_unavailable`, record `--pending-decision`, and stop — substituting an in-session subagent is NOT permitted without explicit Role 1.0 approval.
- **`no_output` of a read-only role** (`task-reviewer`, `fix-planner`): dispatch that role once more with the same brief; never the implementer. A second `no_output` is a blocker.
- **`no_output` of a worker in write mode**: inspect the slot; no automatic retry, because the worker may have changed files.
- **`no_summary`** (a `--require-json` dispatch whose answer holds no JSON object): read the report in the log and judge from it; do not run the worker again for the missing JSON alone.
- **`scope_violation`**: the report names the paths outside `Allowed files` and nothing is reverted. Decide for each path: undo it in the slot, or report the task as blocked so that Role 2.1 amends `Allowed files`. `scope: "not_checked"` means no check ran, and `scope_note` says why.
- **`slot_busy` and `SLOT_BUSY`**: another writer holds the checkout; wait for it, never remove the lock file. Waiting does not help when the caller itself runs inside that writer: a write worker that dispatches a second writer into its own checkout, or a runner started inside a write dispatch. Start it in another checkout.
- **`warning: kept worker record <pid>`**: the kit could not read the start time of that process, so it ended nothing. Look at the process before the next write dispatch into that checkout.
- **Saved work**: `manage_worker_pool.py sync --force-reset` saves the commits, changes and new files of the slot under `refs/d3nexus/saved/<epic>/<task>/<time>` and prints `saved: <ref>`; `git merge --squash <ref>` brings them back, and the next brief of the task names the newest ref. A saved ref also holds untracked files that are not ignored, which can include secrets: never push these refs, and never use `git push --mirror` in such a repository.

## Mid-Stage-3 Amendment Resume

When a `BLOCKED` task exposes a shared upstream assumption (contract, config, fixture, or symbol drift), sweep all remaining open tasks in the epic for the same root assumption and batch-amend them via Role 2.1:
1. Update open task contracts and single-line `[SE-NN]` HLD errata.
2. Mirror task changes via `sync_task_status.py render <epic_dir>`.
3. Validate without writes via `package_epic.py <epic_dir> --check-only`.
4. Re-anchor via `package_epic.py <epic_dir> --revise --reason "<summary>"` (preserves active Stage 3 heartbeat stage/slots and exempts `done` tasks from `check_surgical_anchors`), then commit the `.devtool/`-only amendment (including `.devtool/epic/<epic_dir>/replay_proof.json` whenever `check_epic_readiness.py --replay` generated or refreshed it, since `package_epic.py` verifies its SHA digests without staging files).
5. Tasks that already recorded `RED` before a `.devtool/`-only amendment commit pass Condition 5 without re-running `RED` when `<= 20` linear `.devtool/`-only commits separate `red.head` from `verify.head` and the `RED` row command/expectation is unchanged. A commit of `.agents/contract_sync.json` (an acknowledgement by `sync_contracts.py ack`) counts like a `.devtool/` commit: a commit counts when every file in it is under `.devtool/` or is that file, alone or together, and a commit that touches any other file does not.
6. When `package_epic.py --revise` refuses because of a task that was not amended, for example while its worker still changes files, commit the amendment now and run `--revise` when that task is done.

## A Task Blocked by a Regression Outside Its Allowed Files

When a task returns `BLOCKED` because a row fails on a defect in code outside its `Allowed files` (for example the output of an earlier task), the task itself is not at fault and its slot work stays valid:
1. Keep the slot work: no `--force-reset`, no `git reset`.
2. Role 2.2 dispatches Role 2.1 `fix-planner` with two standing questions: `"product code, test double, or both?"` and `"why did the earlier task's rows not catch it?"`. A revert that makes the row pass names a trigger, not a cause; the plan must name the cause.
3. Role 2.3 lands the plan as a `Fix` commit on the epic branch, not in the slot.
4. In the slot, bring the fix in with `git merge --ff-only <epic-branch>`.
5. Re-record `RED`, run `verify`, and send the task to review as usual.

Raw control characters (an unescaped newline or tab) inside `plan_markdown` can break strict JSON parsing of the planner's answer; the planner escapes them as `\n` and `\t`.

## Headless PTY Pager Guard

Headless worker shells allocate a PTY (`isatty(stdout) == true`), so interactive pagers (`less`) block indefinitely until killed.
- **Non-interactive `cargo nextest` inspection**: always pass `--no-pager` (or set `PAGER=cat NEXTEST_PAGER=cat`) when invoking `cargo nextest list` or `cargo nextest show-config`.
- **Launcher defaults**: `agy_dispatch.py` and `_worktree_storage.py` pin `PAGER=cat`, `GIT_PAGER=cat`, `NEXTEST_PAGER=cat`, `MANPAGER=cat`, `SYSTEMD_PAGER=cat`, and `FLUTTER_SUPPRESS_ANALYTICS=true` unless overridden by the caller or `D3NEXUS_PAGER_GUARD=0`.

## Shared Test State in Pool Slots

Inside a pool slot (`<epic>-slot-<n>`) the sibling slot may run its suites at the same time, and suites can share a test database, ports or temp paths.
- **Serialised suites**: run every suite that touches shared state through `run_task_checks.py`; it runs the test rows of sibling slots of one repository one at a time. Keep ad hoc runs to the single test files you are working on.
- **Failure outside the diff (Parallel-Slot Rerun-and-Classify Rule)**: when a `REGRESSION` or test failure lies outside the reach of the diff while the sibling slot is working, run that test alone and rerun the row once; report both outcomes and classify the root cause (`shared-state contention` vs. `regression`). `run_task_checks.py verify` persists `rerun_after_failure: true`, prior failing row IDs, and active `D3NEXUS_SLOT` diagnostics in `evidence/<task_id>.json` across subsequent passing reruns (resetting only on a fresh `RED` run). Never classify a failure in code you touched as environmental or silently hide a flaky failure.

## Tri-Persona Subagent Execution Model

Operate across the 3-Tier Testing Standard:
1. **Expert QA (Red Team)**: Authors adversarial BDD scenarios (`HP`, `EC`, `ST`, `AR`, `FR`) split cleanly between `[Tier A - Unit]` and `[Tier C - Integration]`.
2. **Principal Engineer (TDD Master — Tier A)**: Executes RED failing test -> minimal GREEN code -> REFACTOR/lint/strict types in task files only.
3. **System Integration & E2E Engineer (Tier C)**: Authors integration/browser suites (`integration_test/`, `*FlowTest.kt`, `App/Tests`, `tests/e2e/`, `tests/integration/`) exercising real DI, navigation, and persistence.

## Anti-Rationalization and Doubt-Driven Verification

Reject rationalizations that cut testing corners:
- **"Node test is sufficient for web UI"**: REJECTED. Node tests prove only pure data logic. Web defects occur in DOM queries and CSS rendering. Tier C requires headless Playwright with Zero-Console-Error watchdog.
- **"Mock data in stub is enough"**: REJECTED. Method stubs bypass JSON deserialization and network interceptors. Wire fixtures from `shared-contracts/` are mandatory, adapter-bound tests must parse raw DTO payloads through the real mapper/deserializer, and fail-open fallbacks must be verified against a real producer/failure path rather than a hand-crafted stub.
- **"Red console errors are harmless warnings"**: REJECTED. Zero-Console-Error rule fails Gate 4 on any browser console error.
- **"Cannot launch simulator, unit test instead"**: REJECTED. Mobile Tier C requires Subcutaneous testing with real DI and in-memory persistence.
- **"HTML ported from mockup, selectors match"**: REJECTED. Tier C2 UI tests MUST assert `getComputedStyle` and `getBoundingClientRect` properties against the Visual Companion design.

**Doubt-Driven Verification Protocol**:
Before claiming done on any task: `CLAIM` Tier C coverage -> `EXTRACT` test reports -> `DOUBT` mock isolation -> `RECONCILE` real headless/subcutaneous tests.

## Landing-Turn Loop & Sibling-Worktree Boundary

- **Pinned parallel work**: Pin `base_pin_sha` at Phase 1 (`d3nexus landing-queue pin-base --epic <epic_slug>`). Intermediate checks and the Pre-Review Gate run against `--base-ref <base_pin_sha>` (`base_mode: "pinned"`, `landing_certified: false`) so parallel merges on `develop` do not invalidate in-flight reviews.
- **Landing-turn loop (after cross-model review convergence)**:
  1. `d3nexus landing-queue enqueue --epic <epic_slug> --branch epic/<epic_slug>`
  2. `d3nexus landing-queue claim --epic <epic_slug>` -> `SYNCING` (`30 min` TTL)
  3. Merge latest `develop` into the epic branch and inspect contract delta (two-phase ack: scoped `check` during parallel work; single owner-approved scoped `ack` + read-diff + regenerated brief if `snapshot_id` moved)
  4. Run Gate 4 `--profile epic --base-ref develop` (`VERIFYING`, never expires while matching `heavy_gate_turn.lock` is live; `15 min` grace post-exit), or `--finalize-pre-review` when live `develop` still matches `base_pin_sha`
  5. `d3nexus landing-queue set-state --epic <epic_slug> --state AWAITING_OWNER` (`55 min` auto-park to `PARKED_READY` without merging, acknowledging, or discarding; resumes ahead of new arrivals)
  6. On explicit owner yes, run `integrate_branch.py land` (`LANDING`, `10 min` TTL, rolls back to `AWAITING_OWNER` on merge failure -> `LANDED`)
- **No peer-chat merge-order coordination**: Read order from `d3nexus landing-queue status [--all-repos] [--json]` and `d3nexus landing-queue advise [--json]`.
- **Sibling-worktree boundary (`Obs 2619`)**: Never mutate sibling epics' worktree task copies (do not run `sync_task_status.py` or edit `.devtool/features/` inside another epic's `.worktrees/<other_epic>/`).
