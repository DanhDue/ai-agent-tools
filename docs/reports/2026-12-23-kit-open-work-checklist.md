# Kit Open-Work Checklist (2026-12-23)

This checklist tracks the work that is still open in the `ai-agent-tools` kit after release `1.47.0`. It is written for the kit owner and for an agent session that picks the work up later.

## Table of Contents

- [How to Use This Checklist](#how-to-use-this-checklist)
- [1. Release 1.47.0 Follow-Ups](#1-release-1470-follow-ups)
- [2. Exposure in the Public Repository](#2-exposure-in-the-public-repository)
- [3. Small-Fix Batch](#3-small-fix-batch)
- [4. Epics to Run Through the Development Lifecycle](#4-epics-to-run-through-the-development-lifecycle)
- [5. Backlog Cards](#5-backlog-cards)
- [6. Limitations Shipped in 1.47.0 That Have No Owner](#6-limitations-shipped-in-1470-that-have-no-owner)
- [7. Open Observations Not Assigned Yet](#7-open-observations-not-assigned-yet)
- [8. Standing Cautions](#8-standing-cautions)

## How to Use This Checklist

- Tick an item only after its check has been run and has passed. Write the commit or the observation resolution next to it.
- An item marked **Owner decision** needs the kit owner's answer before any work starts.
- Observation numbers refer to files in `skill-observations/observation-log/`. Close one with `./bin/d3nexus obs-close`, never by editing the file by hand.
- The state described here is the state on 2026-12-23. Check an item against the code before acting on it.

## 1. Release 1.47.0 Follow-Ups

Release `1.47.0` is commit `5bc60219` on `main`. `main` and the tags `v1.47.0` and `d3nexus--v1.47.0` are on the remote.

- [x] `scripts/release.sh 1.47.0` passed `scripts/verify.sh` before the version bump (304 suites) and after it. The second run reused the cached suite result, because the bump changed only the manifests.
- [x] This machine is refreshed: the Claude Code plugin, the Antigravity clone (all 29 profile paths), the Codex marketplace clone and plugin cache, and the Kiro power report `1.47.0`.
- [ ] Reload each IDE window and restart each CLI session, so the `1.47.0` skills and rules load.
- [ ] On every other machine, follow sections 2.1 to 2.3 of `RELEASE_NOTES.md`: refresh the plugin, reinstall the OOM guard if it is installed, and check each project against the new refusals.
- [ ] Run `d3nexus oom-guard install` on this machine. The guard is installed here. Its staged `macos_oom_guard.py` equals the released file, but its staged `_process_safety.py` is the copy of 2026-12-18.
- [ ] **Owner decision: the local tags of `1.46.1` and `1.46.2`.** `v1.46.1`, `v1.46.2`, `d3nexus--v1.46.1` and `d3nexus--v1.46.2` exist on this machine only. Push them, or delete them. Decided on 2026-12-23: do not push yet; the tags stay local and are not deleted.
- [ ] Correct two statements of the `1.46.1` entry in `CHANGELOG.md` that the Rule B fix made stale: the "active-swap pressure checks" of `safe-run`, and the "active-swap low-disk immunity" of the OOM guard.

## 2. Exposure in the Public Repository

The remote repository is public. The keychain password and 36 of the account addresses were on the remote before `1.47.0`. Release `1.47.0` published the agy permission bypass and six more addresses.

Order decided on 2026-12-23: the removal of the keychain password and of the account addresses runs as one piece of work of its own, with a short design first, after Epic A and before Epic B, and before the next release.

- [x] **Owner decision: the hard-coded keychain password.** The password is the module constant `KC_PASS` in `scripts/agy_quota.py`, `skills/refresh-session/resources/scripts/refresh_session.py` and `skills/audit-account-block/resources/scripts/audit_account_block.py`. It is written inline in `scripts/remediate_profiles.py`, and quoted in `skills/audit-account-block/references/profile-isolation-and-remediation.md`. Only `audit_account_block.py` accepts an override, the environment variable `AGY_KEYCHAIN_PASS`. The value is also visible in `ps` while a command runs. Decide between two options. The first removes the password from the four scripts and from the reference document, so that each script reads `AGY_KEYCHAIN_PASS` and fails when it is unset. The second keeps it. If it is removed, change the keychain password on each machine, because the old value stays in the public git history. Decided on 2026-12-23: remove it; each script reads `AGY_KEYCHAIN_PASS`. On 2026-12-24 the owner chose the environment variable with a fallback to the untracked file `~/.d3nexus/keychain_pass`; the epic `account_exposure_hardening` carries the work. It landed on local `main` on 2026-12-24 (merge `d98a1a50`, not pushed). The owner still has to change the password on each machine with `d3nexus keychain-rotate --apply`; until then the value in the public git history is valid.
- [x] **Owner decision: account addresses in tracked files.** The remote holds 42 distinct Gmail addresses in tracked files: 36 were there at `v1.46.0`, and six arrived with `1.47.0`. The six are in `tests/test_asdl_account_block_and_companion_integration.py` and in the documents of the epic `account_safety_doc_linter_and_shared_contracts`. One of the six has a local part equal to a real profile name on this machine; that profile name was already in 27 tracked files at `v1.46.0`. Check the other five before calling them fixtures. Decide whether real addresses move to an untracked configuration file, and whether the test uses invented names. Observation 2511 proposes a check in `scripts/release.sh` that stops a push which adds such an address. Decided on 2026-12-23: yes, real addresses move to an untracked configuration file and the test uses invented names. Done in the same epic, which also added `d3nexus check-exposure` to `scripts/verify.sh` and closed observations 2511 and 2520. The addresses stay in the public git history. Three backlog cards hold what is left: `task_01_replace_host_profile_names_in_tracked_files`, `task_02_check_exposure_rule_coverage` and `task_03_tests_that_read_host_profile_state`, all in `.devtool/features/` under the epic slug `account_exposure_hardening_followups`.
- [ ] **Owner decision: agy write-mode permission bypass.** Since commit `0e71ae74` of 2026-12-22, every agy write-mode dispatch carries `--dangerously-skip-permissions` (`scripts/persona_config.py`), with no off switch. The worker is not confined to its slot or to the task's `Allowed files`. Decide whether to add an off switch, or to keep the flag and add a check after the run that fails a slot whose diff leaves `Allowed files`. Decided on 2026-12-23: keep the flag and add the check after the run. The work is not started.

## 3. Small-Fix Batch

Six confirmed defects, each small enough to fix without an epic. Work on one branch off `main`, one failing test first for each fix, then `scripts/verify.sh`.

Done on 2026-12-23: branch `fix/small_fix_batch_2026_12`, merged into local `main` as `07cd2cad`, not pushed and not released. `scripts/verify.sh` passed 305 suites, the quality gate (profile `pr`) passed in a clean worktree, and a reviewer of another model family (agy, Gemini) found three defects that commit `0dd168a5` fixes; its second round found none. The six observations are closed. The `## Unreleased` section of `CHANGELOG.md` describes the fixes.

- [x] **2501**: `manage_worker_pool.py triage-fix <slug>` turns the hyphens of a positional slug into underscores and then looks for a slot path that does not exist (`skills/dev-implementation/resources/scripts/manage_worker_pool.py`, `_resolve_cli_epic`). Fixed: `63fe3128`, `0dd168a5`.
- [x] **2479**: `check_task_contract.py --tasks <card>` stops with "the following arguments are required: --hld", so a backlog card without an epic HLD cannot be checked. Fixed: `fa67f4a5`.
- [x] **2457**: `skills/audit-account-block/resources/scripts/test_audit_account_block.py` is not in the `SUITES` list of `scripts/verify.sh`, and nothing compares the list with the test files on disk. The reverse case exists too: the list names `skills/web-quality-check/resources/scripts/test_validate_web_quality.py`, which is not on disk and is skipped without a message. Fixed: `2f2abbe4`, `da908f19`.
- [x] **2450**: `scripts/verify.sh` starts one worker per CPU when `VERIFY_SH_WORKERS` is unset, which makes timing tests fail on a busy host. The compact failure summary of `skills/quality_check/resources/scripts/verify_polyglot_registry.py` is a log tail of 25 lines, so it can show only the last failing suite. Fixed: `c854f6f3`; the tail length of `verify_polyglot_registry.py` is unchanged, and `scripts/verify.sh --quiet` now ends a failed run with one line per failed suite.
- [x] **2490**: five skills tell the agent to use files under `.agents/skills/<skill>/`, a path that does not exist when the skill comes from the plugin: `check_secure_files`, `copy_secure_configurations`, `setup_variants`, `setup_keybindings` and `setup_local_keybindings`. Fixed: `de0495dc`, `0dd168a5`.
- [x] **2508**: `check_epic_readiness.py` relays a `check_task_contract.py --design` warning only when the line mentions `scripts/verify.sh`, so every other design warning is dropped. Fixed: `82a480b4`, `c329c855`, `0dd168a5`; the warning `executable <name> not found on PATH` is not relayed, because it describes the host.

## 4. Epics to Run Through the Development Lifecycle

The kit owner asked on 2026-12-23 for these three epics to be run through `d3nexus:dev-lifecycle`. None has a spec, an epic folder or a branch yet, so each starts at Stage 1 (`d3nexus:dev-brainstorming`). Gates 1, 2 and 5 belong to the kit owner. Run the epics one at a time: they touch the same scripts.

- [x] **Epic A: observation closure loop.** Gate 1 passed on 2026-12-23; the spec is in `.devtool/epic/observation_closure_loop/`. A landed epic leaves the observations it cites open (2505). A staged batch of skill updates was archived as actioned and never installed (2506). `obs-close` archives in the same call and empties `parked_until`, against the documented grace period (2509). Landed on local `main` on 2026-12-24 (merge `12f69c52`, not pushed). Observations 2505, 2506 and 2509 are closed; the staged batch of 2026-11-18 is deleted and its parts that are not live are observations 2531-2536.
- [x] **Epic B: dispatch truthfulness.** A dispatch reports success when agy produced no output (2495). The plan-mode shell prohibition does not reach `run_external_review.py` (2494). A wave hides a returned slot until the whole wave ends (2459). A pool failover repeats a finished gate and drops its pass (2455). Nothing compares free disk with what the build of a wave will need before the wave starts. `--min-free-disk` is opt-in, is one floor for every stack, and tests the current free space before the start and every `2` seconds, so a wave that starts above the floor is stopped in the middle (2499). Backlog cards `task_03` and `task_04` are planned for this epic; their checkboxes are in section 5. Landed on local `main` on 2026-12-25 (merge `5b2269a1`, not pushed). Observations 2455, 2459, 2494, 2495 and 2499 are closed. Still owed: one live dispatch each of agy and Codex, which had no quota on that day; claude and kiro passed.
- [x] **Epic C: gate parity, round 2.** Failures that exist on the base surface only at the final gate (2504). A new file in a run folder breaks an exact-file-set test in a deselected suite (2474). A workspace-wide check row is blocked by the files of a later task (2496). Duplicate scenario tags surface only at the end of the epic (2503). New browser tests are accepted after one green run (2502). New paths of the same task are missing from the planned-directories pool (2493). The arms of a comparison experiment had unequal knowledge (2489). Smaller items: 2456, 2497, 2498, 2500. Landed on local `main` on 2026-12-25 (merge `4560294d`, not pushed). The thirteen observations 2117, 2456, 2470, 2474, 2489, 2493, 2496, 2497, 2498, 2500, 2502, 2503 and 2504 are closed. Two small items are deferred: fence markers of different kinds in the owner check, and pruning of the stored base results.
- [x] **Epic D: reviewer isolation.** Kiro and Claude reviews ran without a sandbox and the review copy held secret files (2570), cleanups removed worktrees in use (2569, 2573), `check-quota --stop` ended the browser (2557), Stage 4 touched other epics (2550), and tests reached the host (2540, 2543); 2568 as well. Done on 2026-12-26: merge `5df2e698`, epic folder `.devtool/epic/reviewer_isolation/`. 2518 is delivered in part and stays open.
- [x] **Local dashboards answered foreign web pages.** Found by a review of Epic D: a page in the browser could make the tasks dashboard open Terminal with a command. Done on 2026-12-26: merge `85cabe5f`.
- [x] **Epic E: misleading gate messages.** Readiness quoted the last line instead of the first problem (2525), a compact gate showed the log of an older run (2558), a quota skip named the reset of a window that still had quota (2564), the review runner did not name the excluded model families (2467), and text behind the last review round was read as part of it (2475). Correct tasks failed on a bracket in a test parameter, a neighbouring browser test or a file that the epic itself creates (2530, 2576, 2579). A planned test outside every `TIER-C` row, a `RED` run that did not load its test file and parallel work on the same files are now reported (2235, 2545, 2132), with the queue order of a sibling epic (2187). Done on 2026-12-27: epic folder `.devtool/epic/gate_message_truthfulness/`. 2132, 2235 and 2545 are delivered in part; its table names what stays open.
- [ ] **Tighter reading rules for sandboxed reviewers.** A reviewer can still read ordinary folders outside its copy, such as other projects. Allow only the copy and the system folders that the CLI needs. **Owner decision**: whether to do it.
- [ ] **The quota page in the chat.** `/check-quota` shows a page that is opened as a file, and its buttons no longer work since `85cabe5f`. Say so in `skills/check-quota/SKILL.md`, or show the page of the server.

## 5. Backlog Cards

The cards are in `.devtool/features/`, under the epic slug `dispatch_supervision_pool_and_full_auto_safety_followups`. None of them has a Verification table yet. Since the fix of 2479, `check_task_contract.py --tasks <card>` checks a card without an HLD; each of the four cards that were open then reports five problems. The cards `task_01_slot_reset_outside_own_worktree.md`, `task_03_recover_unfinished_work_in_preserved_slot.md` and `task_04_orphan_workers_after_supervisor_sigkill.md` are in the same folder with status `done`; they are not open work.

- [ ] `task_02_review_signal_handler_unbounded_wait` (low): the stop handler of `run_external_review.py` can wait without a limit on Python 3.15.
- [x] `task_03_recover_unfinished_work_in_preserved_slot` (medium): uncommitted work in a preserved slot could not be continued. Done in Epic B: a reset saves the work under `refs/d3nexus/saved/` first.
- [x] `task_04_orphan_workers_after_supervisor_sigkill` (medium): workers survived a `SIGKILL` of their supervisor and nothing detected them. Done in Epic B: worker records, and the next writer of the checkout ends an orphan.
- [ ] `task_05_slot_worktree_guard_residuals` (low): the remaining gaps of the `SLOT_NOT_A_WORKTREE` guard.

## 6. Limitations Shipped in 1.47.0 That Have No Owner

The full list is under "Known limitations" in the `1.47.0` entry of `CHANGELOG.md`. The items below are the ones judged to be defects and not design limits; the selection is a judgment, so read the full list before planning an epic.

- [ ] `preflight_low_swap_disk` (`skills/quality_check/resources/scripts/_host_heavy_semaphore.py`) is never called, so `D3NEXUS_LOW_SWAP_DISK_PREFLIGHT_GB` has no effect and no low-disk check runs before a heavy capability.
- [ ] `skills/web-quality-check/resources/scripts/validate_web_quality.py --no-cache` does nothing when the script is run directly.
- [x] `scripts/dev_config.py` and several skill passages still describe exit `3` as the default on load-bearing epics. None names `--strict-cross-family`. Done in Epic E, except lines 75 and 187 of `docs/reports/2026-12-17-lean-factory-workflow-evaluation-and-tune-guide.md`.
- [ ] `skills/dev-implementation/resources/scripts/resolve_task_quality_plan.py` can accept a waiver that `sync_contracts.py` rejects, so readiness can pass a case that Gate 4 fails.
- [ ] An epic whose tasks hold no directives gets no `replay_proof.json` (`skills/dev-implementation/resources/scripts/replay_task_text.py`), so `--strict-replay-proof` fails for it.
- [x] `permission_denied_plan_mode` was written as text only (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`); no code read the key. Done in Epic B: the runner reads it and asks the reviewer again.
- [ ] No `SKILL.md` mentions the flags added to `sync_contracts.py`, `PENDING_RFCS`, or the `resume_context.py` options `--no-sync-title` and `--keep-pending`.

Two decisions about the release record:

- [ ] **Owner decision: review coverage.** The code review of `quality_gate_cache_coverage_and_host_load` and of `quality_providers_bootstrap_and_stage4_integration` was one round by a reviewer of the author's model family. Decide whether to run a cross-family review of the two merges after the fact. Decided on 2026-12-23: yes, when the Codex quota is available again. Not run yet.
- [x] **Owner decision: gate ledger.** `.devtool/GATE_LEDGER.md` held 24 uncommitted rows in the working copy, among them the Gate 4 rows of the last four epics. Decided on 2026-12-23: commit them. Done in the commit that records this decision. Section 4 of `RELEASE_NOTES.md` still describes the uncommitted state of `1.47.0`.

## 7. Open Observations Not Assigned Yet

The log held 77 active observations when this checklist was written. Sections 3 and 4 covered 25 of them, and section 2 cites one (2511). The other 51 are grouped below, by title; each group is a candidate for a later epic or for closing after a check against the code. After the six closes of section 3 and three new entries (2512, 2513, 2514), the log holds 74.

| Theme | Observations | Count |
| :--- | :--- | ---: |
| Design-time checks and readiness | 2117, 2132, 2153, 2159, 2187, 2235, 2350, 2448, 2451, 2452, 2453, 2481, 2510 | 13 |
| Review and fix quality | 2124, 2348, 2461, 2462, 2464, 2465, 2467, 2469, 2473, 2475, 2480, 2482, 2507 | 13 |
| Test integrity | 2199, 2345, 2449, 2458, 2466, 2470, 2476, 2478, 2488 | 9 |
| Worker, host and storage safety | 2337, 2338, 2349, 2393, 2477, 2487 | 6 |
| Shared contracts | 2483, 2484, 2485 | 3 |
| Browser and product tooling | 2182, 2183, 2184, 2185, 2420, 2438 | 6 |
| Evaluation method | 2065 | 1 |

- [ ] Check each observation of the "Browser and product tooling" group against the product repository it came from, and move it to that repository's backlog if the kit has nothing to change.
- [x] Check 2117 against Epic C before closing either: its open part (readiness never ran the epic quality profile on the base commit) overlapped 2504. Epic C settled both with `d3nexus base-gate`, and 2470 of the test integrity group as well.
- [x] Pick the next epic from the two largest groups after Epics A, B and C have landed. Epic E took 2132, 2187, 2235, 2467 and 2475 from them.
- [ ] Assign 2512, 2513 and 2514, which were logged after the table was written. 2512: the downstream-tests step of the quality gate walks into git-ignored directories, so the gate fails in a checkout that holds `skill-observations/skill-updates/2026-11-18/`; run the gate in a clean worktree until it is fixed.

## 8. Standing Cautions

- The staged batch of 2026-11-18 and its `apply_staged_updates.sh` were deleted on 2026-12-24 without being installed. `skill-observations/skill-updates/PENDING.md` lists no batch. Observations 2531-2536 record the parts that never went live.
- Never choose an observation id by hand. Use `./bin/d3nexus obs-new --slug <slug>`.
- Never run `ag_run` or a `<profile>-cli` alias from an agent shell. Use `zsh -ic`.
- `scripts/verify.sh` on local `main` picks its worker count from the host load (fix of 2450). A checkout older than `07cd2cad` still needs `VERIFY_SH_WORKERS=4` or lower on a busy host.
- `git push` needs an explicit yes from the kit owner each time.
