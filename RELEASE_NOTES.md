# Release Notes: d3nexus v1.47.0

- **Release Date:** December 23, 2026
- **Version:** `1.47.0`
- **Git Tag:** `v1.47.0`, `d3nexus--v1.47.0`

---

## Executive Summary

`v1.47.0` publishes nine epics that were merged between 2026-12-17 and 2026-12-23, and the fixes made between them. It is also the first release to reach the remote since `v1.46.0`: versions `1.46.1` and `1.46.2` were committed and tagged on the maintainer's machine only, so their changes arrive with this one. Their notes are in `CHANGELOG.md`; their tags are not published.

Four changes need attention before a project updates:

1. **Headless `agy` write-mode workers run without agy permission checks.** Every such dispatch now carries `--dangerously-skip-permissions`. The worker is not confined to its slot or to the task's `Allowed files`. The flag is set in `scripts/persona_config.py` and has no off switch.
2. **Many checks now block where they used to pass.** Design-time checks, readiness, packaging, the worker pool, the quality gate and `sync_contracts.py ack` each gained refusals. They are listed per epic in [What to Do After Updating](#2-what-to-do-after-updating).
3. **A load-bearing epic no longer stops when every cross-family reviewer is spent.** `run_external_review.py run --auto-quota` now warns and falls back to a same-family reviewer. Pass `--strict-cross-family` to keep the old exit `3`.
4. **Test commands run by an agent are now guarded (from `1.46.1`, first published here).** A `PreToolUse` hook on the Claude Code `Bash` tool and the Antigravity `run_command` tool refuses a test command with a disabled timeout, or with an unbounded or oversized worker count (for example `pytest -n auto`). It reroutes other raw test runs through `d3nexus safe-run`. `safe-run` stops a run at its wall-clock limit, `180` to `900` seconds depending on the stack, with exit `124`. Bound the flags, split a long run, call `d3nexus safe-run` yourself with `--wall-timeout-secs <n>`, or prefix one command with `D3NEXUS_BYPASS_SAFE_RUNNER=1`. Details are in the `1.46.1` entry of `CHANGELOG.md`.

The full list of changes, with file names, flags and exit codes, is the `1.47.0` entry of `CHANGELOG.md`.

---

## 1. What Changed

| Epic | What it changes for someone who uses the kit |
| :--- | :--- |
| `kit_foundation_hygiene_and_memory` | Charter scaffolding now covers native Android and iOS, observation-log commands follow `D3NEXUS_OBS_DIR` and fail on a missing path, and `resume_context.py` keeps the next step, pending decisions and the main checkout intact. |
| `external_review_isolation_and_failover` | External reviews now run in a detached worktree pinned to the reviewed commit, skip expired logins instead of stopping, check reviewer availability before the test suites run, and can restart rounds with `--new-revision`. |
| `account_safety_doc_linter_and_shared_contracts` | Fixes the account audit, document linter, shared-contract sync, impact analysis, quota daemon and Visual Companion server; `sync_contracts.py ack` now refuses uncommitted Hub contracts, and `check` reports pending RFCs separately from drift. |
| `quality_gate_cache_coverage_and_host_load` | The quality gate checks build outputs before reusing a cached `PASS`, resolves the base branch instead of assuming `main`, reports host problems as `BLOCKED`, and stops passing diff coverage that measured no lines. |
| `dispatch_supervision_pool_and_full_auto_safety` | Dispatches end the whole worker tree when stopped, the worker pool refuses to reset a slot that holds work, and Full Auto `log-decision` requires a valid `stage`. |
| `tasks_dashboard_parallel_telemetry_and_timing` | The `check-tasks` dashboard shows parallel quality checks, finds reviews written in side worktrees, marks completed standalone plans `done` and starts an epic's clock at its Stage 1 spec; `estimate_heartbeat.py` accepts `scheduled`. |
| `quality_providers_bootstrap_and_stage4_integration` | Stage 4 can merge the base into a branch without rewriting commit SHAs, validators reject symlinked build-directory mounts and gain a mobile `--preflight`, and the Rust warm base evicts old Cargo profiles. |
| `readiness_packaging_and_contract_parser_hardening` | Design-time validators reject fewer valid task files and catch more design mistakes before a worker starts; packaging a queued epic now passes readiness, and Gate 1 refuses filler replies. |
| `tierc_provenance_done_gate_and_shift_left_replay` | Design-time checks now catch task contracts that used to fail only at a Stage 3 done gate, a Stage 3 revision keeps the epic's state, and the Pre-Review Gate and `finalize-slot` run more checks. |

Changes outside the epics:

- The macOS OOM guard no longer kills build and test workers when the disk is low but RAM is plentiful, and the quality gate and `d3nexus safe-run` use the same limits.
- `d3nexus obs-new` creates an observation file under the id lock, `d3nexus obs-check` is the strict schema check, and a malformed file in the shared observation log is a warning in `scripts/verify.sh`, not a failure.
- The lifecycle runner accepts `PASS` and `READY_FOR_REVIEW` from a task-implementer, and a `required_outputs` path that cannot be read in full is never cached.
- Slot commands of the worker pool refuse a directory that is not the slot's own worktree (`SLOT_NOT_A_WORKTREE`). This is a follow-up fix of `dispatch_supervision_pool_and_full_auto_safety`, merged after the epic, and its notes are listed under that epic.

---

## 2. What to Do After Updating

### 2.1 Refresh the installed plugin on each machine

- **Claude Code**:

  ```bash
  claude plugin marketplace update danhdue-agent-tools
  claude plugin update d3nexus@danhdue-agent-tools
  ```

- **Antigravity**:

  ```bash
  git -C ~/.gemini/config/plugins/d3nexus pull --ff-only
  ```

  A machine with several isolated Antigravity profiles may hold one clone per profile home (`~/antigravity_homes/<profile>/.gemini/config/plugins/d3nexus`). Run the command with `-C` set to each clone.

- **Codex**:

  ```bash
  codex plugin marketplace upgrade danhdue-agent-tools
  codex plugin add d3nexus@danhdue-agent-tools
  ```

- **Kiro CLI**:

  ```bash
  kiro-cli powers install https://github.com/DanhDue/ai-agent-tools.git
  ```

Reload the IDE window or start a new CLI session afterwards, so the `1.47.0` skills and rules load.

### 2.2 Reinstall the macOS OOM guard, if it is installed

```bash
d3nexus oom-guard status
```

If the output contains `plist_installed=True`, install the guard again:

```bash
d3nexus oom-guard install
```

The LaunchAgent runs a staged copy of the guard, so it keeps the old limits until it is installed again. The guard first shipped in `1.46.1`, so a machine that updates from `1.46.0` has never had it. Installing it there is optional: it starts a LaunchAgent that can stop build and test processes under memory pressure.

### 2.3 Check each project against the new refusals

**`kit_foundation_hygiene_and_memory`**

- **Existing native Android or iOS charter**: it does not gain the new globs. Run `d3nexus charter init --dry-run` and copy the missing ones; `--force` overwrites the file.
- **`D3NEXUS_OBS_DIR` is set**: `$D3NEXUS_OBS_DIR/observation-log/` must exist, or the `obs-*` commands exit `2`. It now wins over a repository's own log.
- **`observation_log_tools.py check` (section 10b of `scripts/verify.sh`) with `--log-dir` or `D3NEXUS_OBS_LOG`**: a missing path exits `2`; it was `0`.
- **Tracked `skill-observations/`**: add `skill-observations/observation-log/.obs.lock` to `.gitignore`.
- **Scripts around `--state`**: match the prefix `Recorded state for epic`. A status with `stop`, `stopped` or `quota` now keeps the pending decision.
- **Readers of Gate 1 or 2**: use `resume_context.py --check-gate <n> --epic <epic>`; the Markdown entry may be in the worktree ledger.

**`external_review_isolation_and_failover`**

- **Logins**: run `claude auth login` (or log in to `codex`) for accounts that `check-quota` now shows as `NEED_LOGIN`.
- **Task `Needs:` variables**: export them before a review. An unset one now exits `2` (`missing required task Needs env variable(s)`); before, the suite ran and failed later.
- **Concurrent reviews**: a second `run` for the same epic and kind exits `2`.
- **Disk**: a review needs room for one more checkout under `.worktrees/`; a blocked disk budget exits `2`.
- **Slow reviewers**: pass `--startup-idle-timeout <seconds>`, or `0`, if a reviewer is cut off at `180` seconds.
- **Review file readers**: your own scripts must skip `## Superseded Rounds`. Automation should pass `--expected-round-sha` to `record-decision`.

**`account_safety_doc_linter_and_shared_contracts`**

- **`sync_contracts.py ack`**: exits `1` with `UNCOMMITTED_HUB_CONTRACTS` when a Hub contract file is modified, untracked or differs from `HEAD`. Commit in the Hub and run `ack` again, or pass `--allow-uncommitted-hub`.
- **`UNREPRODUCIBLE_HUB_PROOF` warning**: commit the Hub and run `ack` again to clear it. The exit code is unchanged.
- **`sync_contracts.py check` status**: pending RFCs alone now give `PENDING_RFCS` and `has_drift: false`. `check --strict` still exits `1`; a script that tests `DRIFT_DETECTED` or `has_drift` must also read `pending_rfc_count`.
- **`stateDiagram-v2` labels**: a transition label with `;`, `--` or `->` after the colon now fails `check_document.py` with exit `1`.
- **`server_code_mtime`**: the `/api/status` value is a fingerprint, no longer a Unix timestamp.

**`quality_gate_cache_coverage_and_host_load`**

- **Base branch**: a git repository with no `origin/HEAD` is now `BLOCKED` (`unresolved_base_ref`) when it has neither a local `main` nor a local `develop`. It is also `BLOCKED` when it has both and `HEAD` is already contained in one of them, or history cannot tell which one it forked from. Set `"base_ref"` in `.agents/quality/check_quality.json` or pass `--base-ref`.
- **Runner exit code**: `verify_polyglot_registry.py` exits `2`, not `1`, when blocked by `unresolved_base_ref`, `host_busy`, `host_low_swap_disk` or `host_oom_guard_kill`.
- **Floor files**: a `--package-floors` entry whose `floor` is above its truncated `baseline` now ends `BLOCKED` with exit `2`. Write the file again with `--write-package-floors`.
- **Diff coverage output**: `check_diff_coverage.py` can print `NOT_APPLICABLE:` where it printed `PASS: diff=100.0%`. A required provider with only `NOT_APPLICABLE` checks is `BLOCKED`.
- **`required_outputs`** is opt-in: add it where a later capability needs a build output.

**`dispatch_supervision_pool_and_full_auto_safety`**

- **`log-decision` without `stage`**: exits `2`. Add `"stage"` to the JSON or pass `--stage <stage>`.
- **`PIVOT_EXHAUSTED_FIX_LOOP`**: a second `FIX_LOOP` decision for the same `pivot_key` exits `2`. Escalate it.
- **`SLOT_PRESERVED_FAILED`**: `sync`, `init` and runner `--resume` stop. For a committed `done` task run `manage_worker_pool.py finalize-slot --slot <n> --task <task_id> --resume-merge`. Otherwise save the work, then run `manage_worker_pool.py sync --slot <n> --status idle --force-reset`.
- **`SLOT_NOT_A_WORKTREE`**: move the files you need out, delete the slot directory, run `git worktree prune`, then `manage_worker_pool.py init`.
- **`EPIC_SLUG_MISMATCH`**: exit `1`. Pass the `--epic-slug` that matches the task metadata and the `epic/<slug>` branch.
- **`sweep-observations` before Gate 5**: run `manage_worker_pool.py sweep-observations --epic-dir <epic_dir> --list` and record each one, or `audit_epic.py` prints `HUMAN_READ_REQUIRED: yes reasons=unswept-task-observations`.
- **`agy` without a profile pool**: dispatches on one host profile now run one after another.

**`tasks_dashboard_parallel_telemetry_and_timing`**

- **Dashboard daemon**: restarting it is recommended so it loads the new scripts: `check-tasks --stop`, then `check-tasks --ui`.
- **Default review round**: `/api/review` (`round`) and `/api/epic/history` (`round_principal`, `round_cross`) no longer return Round 1 by default. Pass the round number to get a fixed round.
- **Epic list**: every design spec without an epic folder, plan or ledger milestone now appears as `unstarted`, and a fully ticked plan with no active worktree appears as `done`.
- **Kit developers**: section 59 of `scripts/verify.sh` drives headless Chrome and fails, not skips, when no Chrome is found in `CHROME_BIN`, the macOS application path or `PATH`.

**`quality_providers_bootstrap_and_stage4_integration`**

- **`pool_mounts`**: change `"mode": "symlink"` to `"cow_copy"` on `.gradle`, `.build`, `build`, `.dart_tool` and `target` paths, or the registry is `BLOCKED` (`forbidden_symlink_pool_mount`).
- **Mobile manifests**: remove `docs` and `.devtool` from `capability_cache.test.closure`, or validation is `BLOCKED` (`non_hermetic_test_closure`).
- **Playwright harness**: put `--cwd`, `--web-server-cmd` and `--healthcheck-*` before `--test-cmd`. Everything after it goes to the child.
- **Web UI audit**: new `orphaned_class` failures can appear for classes set in `*.js` or `*.ts`, and for pages using a class from an unlinked stylesheet.
- **Rust**: a warm now deletes non-`debug` profiles idle for `14` days, `target/release` included. Set `D3NEXUS_WARM_SWEEP=0` to keep them.
- **Flutter**: `scripts/ensure_bindings_flutter.sh` now runs at every worktree bootstrap; a failure stops it.
- **SDD plans in a linked worktree**: move `<worktree>/.superpowers/sdd/<plan-slug>/` to the primary checkout, or export `SDD_WORKSPACE=<worktree>/.superpowers/sdd`. Otherwise the workspace starts empty.

**`readiness_packaging_and_contract_parser_hardening`**

- **Design and readiness checks that now fail**: fix the epic documents, then rerun `check_task_contract.py --design` and `check_epic_readiness.py`. Causes: a link to an untracked, unstaged file (R1); a Cargo `RED` row expecting `exit 1`; an unknown kit-script option; `check_bdd_traceability.py tests` without `--scenarios` and `--roots`; an unparseable `Allowed files:` bullet; an empty `## Spec Requirements` cell; a `wave-order inversion`; a `TIER-C` file in no `Integration results` command where the roots were in backticks.
- **HLD Status still `Queued` on an epic packaged earlier**: change it by hand to `Packaged (<date>) — queued`. `package_epic.py --revise` and `--reground` do not rewrite it, and the post-write R7 check rolls the revision back.
- **Queued epics**: run `sync_task_status.py check-prereqs`, `check-conflicts` and `promote <epic_dir>` before Gate 3.
- **Gate 1**: reply with an explicit approval such as `spec approved`; `ok, continue` is refused.

**`tierc_provenance_done_gate_and_shift_left_replay`**

- **`## Spec Errata`**: `package_epic.py` exits `1` unless every bullet is a single-line `- **[SE-NN] <title>**: <text>`. Check with `package_epic.py <epic_dir> --check-only`.
- **Readiness R1**: fails when `Allowed files` touch a `.agents/contract_map.json` domain, no task lists `.agents/contract_sync.json` or `.agents/contract_map.json` and the HLD declares no exemption; also when a `pr_impact` lockstep counterpart is not planned.
- **`check_task_contract.py --design`**: new problems: Tier C test path without an integration token, device-bound `RED` row without a recognised `Needs:` token, single-test `TIER-C` filter without a `Covers:` id, `MEASURE` row reading an unwritten evidence file.
- **`--profile pr`**: runs more capabilities. Opt out with `--no-fast-epic-static` or `heavy_capabilities`.
- **`finalize-slot`**: fails when the manifest `security` capability exits non-zero.
- **Scenario ids**: `check_bdd_traceability.py tests --results` fails on an id tagged on two tests.
- **`replay_task_text.py --run-rows`**: exits `3` when a task has nothing to replay; before, `0`.
- **`replay_proof.json`**: commit it by hand after `check_epic_readiness.py --replay`.

**Changes outside the epics**

- **agy write-mode workers run without permission checks**: every agy write-mode dispatch now carries `--dangerously-skip-permissions`. The worker is not confined to the slot or to `Allowed files`. The flag is set in `scripts/persona_config.py` and has no off switch.
- **A load-bearing epic falls back to a same-family reviewer instead of exiting `3`**: exit `3` now means every eligible reviewer, same-family included, is spent. Pass `--strict-cross-family` yourself to keep the old rule, or check each round's `- **Family**:` line before Gate 5. The line holds `(same-family fallback)` after an `--auto-quota` fallback and `(same-family)` when `--cli` named a same-family provider.
- **Remove dependency folders such as `node_modules` from `required_outputs`**: a listed directory that holds a linked folder is never cached.

---

## 3. Known Limitations

- **`kit_foundation_hygiene_and_memory`**
  - `--no-sync-title`, `D3NEXUS_NO_SYNC_TITLE` and `--keep-pending` appear only in `resume_context.py --help`; no skill or rule mentions them.
  - A progress status such as `Implemented quota fix` counts as paused and keeps the pending decision without a message.
  - The `--compact` snapshot drops section headings, so next-step and status lines are not labelled.
  - `--complete` untracks force-added ignored files only in the active repository or worktree.
- **`external_review_isolation_and_failover`**
  - The review round limit is unchanged; `--new-revision` is the new way past it.
  - The startup check for `claude` and `agy` infers activity from CPU time and session files. A live reviewer that shows neither for `180` seconds is stopped.
  - An unbracketed finding needs a path with a file extension (or one under `bin/`, `scripts/`, `skills/`, `tests/`, `rules/`, `hooks/`) and an em or en dash.
  - The host `HOME` rule covers only CLIs the kit launches. A `claude` started by hand inside a profile still uses that profile's login.
- **`account_safety_doc_linter_and_shared_contracts`**
  - `audit_account_block.py` keeps a hard-coded keychain password fallback and hard-coded host account details.
  - `ack --fail-on-pinned-tests` exits `1` after the watermark is written; it reads test files and does not run them.
  - A Hub outside git is recorded as `uncommitted`, so `check` and `diff-check` always warn `UNREPRODUCIBLE_HUB_PROOF` for it.
  - No `SKILL.md` mentions the new flags, `PENDING_RFCS` or the new report fields.
- **`quality_gate_cache_coverage_and_host_load`**
  - `validate_web_quality.py --no-cache` does nothing when the script is run directly; use `verify_polyglot_registry.py --no-cache`.
  - There is no low-disk check before a heavy capability starts: `preflight_low_swap_disk` is never called, so `D3NEXUS_LOW_SWAP_DISK_PREFLIGHT_GB` has no effect.
  - The base ref is resolved, and can block, even when no capability uses `{base_ref}`.
  - A gate timed by `host_tuning.py bench` skips its own heavy-slot queue and host load gate.
- **`dispatch_supervision_pool_and_full_auto_safety`**
  - A dispatch never switches to another model on its own.
  - Workers survive a `SIGKILL` of their supervisor, and nothing detects the orphan (open card `task_04_orphan_workers_after_supervisor_sigkill`).
  - Uncommitted work in a preserved slot cannot be continued: `--force-reset` wipes it, and `--resume-merge` needs a clean slot with a `done` task (open card `task_03_recover_unfinished_work_in_preserved_slot`).
  - `SLOT_NOT_A_WORKTREE` gaps: tree snapshots are not guarded, a symlinked slot path passes, and `init` fails with git exit `128` on a deleted slot that is still registered (open card `task_05_slot_worktree_guard_residuals`).
  - The stop handler of `run_external_review.py` is unchanged and can hang on Python 3.15 (open card `task_02_review_signal_handler_unbounded_wait`).
  - Observations without a decision do not fail `audit_epic.py`.
- **`tasks_dashboard_parallel_telemetry_and_timing`**
  - A review committed in a clean side worktree that is not named after the epic is not found.
  - `.devtool/archive/` is not read for `done` epics. The git date is used only for `*-design.md` files tracked at `HEAD`, at most `2` per epic.
  - An `/api/review` request not limited to the epic can show the legacy `.devtool/review_results.md` in place of the epic's file when it has a higher verdicted round.
  - Plan checkboxes are counted for `-` and `*` bullets, not `+`.
- **`quality_providers_bootstrap_and_stage4_integration`**
  - The quality gate does not run the disk, `*.profraw` or Flutter bindings checks. Call a validator with `--preflight` to run them.
  - The `12` GiB preflight limit and the `14` day profile limit cannot be configured.
  - The Rust size rule uses the size recorded at the last warm. Later growth at the same `HEAD` is caught only by the `7` day rule.
  - The new `check-conflicts` lines are text heuristics and can name files that do not conflict. When an active conflict exists, only `--json` shows them.
- **`readiness_packaging_and_contract_parser_hardening`**
  - The lockfile, manifest and return-shape warnings show only when `check_task_contract.py --design` is run directly; readiness R1 forwards only warnings that mention `scripts/verify.sh`.
  - The kit-script option check skips parsers built dynamically and reports an abbreviated long option (`--scen`) as unknown.
  - `cargo --locked test` (a flag before the subcommand) is not recognised by the Cargo checks.
  - Spec traceability matches the literal `REQ-<n>` or `AC-<n>` id in task files only.
- **`tierc_provenance_done_gate_and_shift_left_replay`**
  - `check_epic_readiness.py` relays only the `--design` warnings that mention `scripts/verify.sh`; run `check_task_contract.py --design` directly to see the others.
  - `check_task_contract.py` requires `--hld`, so a card without an epic HLD cannot be checked.
  - `downstream_tests` is Python-only, and design-time Tier C provenance covers only pytest, `dart`/`flutter test` and `cargo` commands.
  - The readiness lockstep failure has no exemption.
  - The resolver can accept a waiver that `sync_contracts.py` rejects, so readiness can pass a case that Gate 4 fails.
  - An epic whose tasks hold no directives gets no `replay_proof.json`, so `--strict-replay-proof` fails for it.
- **Changes outside the epics**
  - The plan-mode note that `run_external_review.py` gives agy reviewers (`_AGY_PLAN_MODE_STATIC_NOTE`) is advisory only.
  - The read-only allowlist names `command(*)`, while the briefs say shell is denied in plan mode. The tests check the argv only.
  - `permission_denied_plan_mode` is text only; no code reads the key.
  - The `scripts/dev_config.py` warning and several skill passages still describe exit `3` as the default on load-bearing epics. None names `--strict-cross-family`.
  - `d3nexus obs-close` archives in the same call and empties `parked_until`. The task-observer references say a file resolved today stays until the next day.
- **Review coverage**
  - The recorded cross-model code review of `quality_gate_cache_coverage_and_host_load` and of `quality_providers_bootstrap_and_stage4_integration` is one round by a reviewer of the same model family as the author (`review_results.md` in each epic folder marks it `same-family`). No other family reviewed their code.

---

## 4. How This Release Was Verified

- **Full kit verification**: `scripts/release.sh` runs `scripts/verify.sh` on the release tree twice, before and after the version bump. When the checkout holds a change outside the release files, both runs use a clean detached worktree of `HEAD` plus the release files; otherwise they run in the checkout. It does not commit, tag or push unless both runs pass.
- **Epic gates**: each of the nine epics was merged to `main` after its own Gate 4 run. The Gate 4 rows of the first five epics in the table of section 1 are in `.devtool/GATE_LEDGER.md`. The rows of the last four are recorded in the maintainer's working copy and are not part of this release. For four of the first five, the commit named in the ledger row predates a rebase and is not in the history of `main`.
- **Review coverage**: two epics were code-reviewed by the author's model family only; see [Known Limitations](#3-known-limitations).
- **These notes**: each epic's entries were written from the code on `main` at `404db785`, statement by statement, by reading the code. The cited tests were located, not run again for the notes.
