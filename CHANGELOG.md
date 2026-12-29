# Changelog

Notable changes per release. Starts at 1.1.0 — earlier versions were released without notes.

Versions follow `MAJOR.MINOR.PATCH`. A bump is **required** for any release: `claude plugin update`
compares the version in `.claude-plugin/plugin.json` and does nothing when it is unchanged, leaving
every installed machine on the old cached copy.

---

## 1.50.1 — 2026-12-30

Aligns the heavy-gate disk floor displayed by `d3nexus landing-queue status` with the `10.0 GiB` solo / `20.0 GiB` concurrent rule enforced by `_host_heavy_semaphore.py`.

### Fixed

- **`d3nexus landing-queue status` displays the effective heavy-gate disk floor (`scripts/landing_queue.py`, `tests/test_mlq_landing_queue_unit.py`, `tests/test_mlq_landing_queue_integration.py`)**: `read_heavy_gate_status()` now resolves `disk_floor_gib` in the same order as `_check_gate_resource_floors()`: `D3NEXUS_GATE_MIN_FREE_DISK_GB` env override, then per-project `gate_min_free_disk_gb` from `.agents/quality/check_quality.json`, then `20.0 GiB` when any `heavy_quality_slot_*.lock` is held or `10.0 GiB` when running solo. Before, it always displayed `20.0 GiB` unless the env var was set.

---

## 1.50.0 — 2026-12-29

Coordinates parallel epics on one repository and machine through a zero-daemon landing queue, a machine-wide heavy-gate turn lock, pinned Pre-Review bases, and two-phase shared-contract acknowledgements (`multi_epic_landing_queue`), alongside batches of documentation hygiene (`obs_batch2_docs_hygiene`), targeted reliability/exposure fixes (`obs_batch3_code_fixes`), claim/evidence rules (`claim_evidence_rules`), negative-proof tactics, gate message truthfulness (`gate_message_truthfulness`), and clean plugin installs.

### Changed

- **Documentation hygiene and consolidated UI/test lessons (epic `obs_batch2_docs_hygiene`; `skills/dev-implementation/references/ui-and-test-lessons.md`, `skills/dev-implementation/references/worker-execution-rules.md`, and 20+ skill/reference files)**: consolidates ten recurring UI and test lessons (`2448`, `2556`, `2562`, `2572`, `2597`, `2600`, `2602`, `2605`, `2608`, `2627`) into one on-demand reference linked by relative load-triggered pointers without raising any `SKILL.md` word or byte cap; updates packaging/lifecycle prose to match `package_epic.py` dated states, standardizes `d3nexus` CLI references and `#2-commit-message-format-universal-standard` anchors (`tests/test_tto_docs_and_slimming.py`), and registers `tests/test_ob2_docs_hygiene_integration.py` in section `72` of `scripts/verify.sh`.
- **Heavy-gate disk/memory preflight, pinned-base mode, and workflow skills (epic `multi_epic_landing_queue`; `skills/quality_check/resources/scripts/_host_heavy_semaphore.py`, `verify_polyglot_registry.py`, `_capability_cache.py`, `validate_quality_contract.py`, `skills/quality_check/resources/schemas/check-quality.schema.json`, `skills/impact-analysis/resources/scripts/check_code_impact.py`, and 7 skills/references)**: unifies host lock resolution across isolated profiles using the real home directory; adds an unconditional automatic heavy-gate disk floor (`10.0 GiB` single / `20.0 GiB` when `other_heavy_steps()` detects a concurrent heavy step) and memory preflight configurable per project via `gate_min_free_disk_gb` / `gate_min_free_memory_gb` in `.agents/quality/check_quality.json` (this kit sets `"gate_min_free_disk_gb": 5.0`) or `D3NEXUS_GATE_MIN_FREE_DISK_GB` / `D3NEXUS_GATE_MIN_FREE_MEMORY_GB`; records `base_mode` (`branch` vs `pinned`) and `landing_certified` on `gate4_receipt.json`, diagnoses `base_ref_moved` cache misses and `BASE_MOVED_DURING_RUN`, and classifies `hot_shared_doc` divergence in `check_code_impact.py`.
- **Exposure check fails on newly added profile names while `package_epic.py` redacts OSS handoff PICs (epic `obs_batch3_code_fixes` + follow-up; `scripts/check_exposure.py`, `skills/dev-implementation/resources/scripts/run_task_checks.py`, `skills/dev-lifecycle/resources/scripts/package_epic.py`, `skills/dev-lifecycle/references/handoff-template.md`)**: diff-scoped `--staged` and `--base <ref>` exposure scans now fail (exit `1`) on newly introduced host profile names (`E3`) while unchanged baseline files stay warnings; `run_task_checks.py` masks profile names in evidence tails; `package_epic.py` redacts `PIC` to `role-2.1-architect` when `charter.json` marks `tier: "oss"`.
- **Persona limit contract test checks keys instead of full dict (`tests/test_trc_persona_limits.py`)**: allows project-local model aliases and persona overrides in `.agents/config/personas.json`.

- **Rules about a claim and its evidence stand where an agent makes the claim (`dev-brainstorming`, `dev-designer`, `writing-plans`, `test-driven-development`, `verification-before-completion`, `systematic-debugging`, `security-audit`, `flutter-ui-audit`, `dispatching-parallel-agents`, `cross-model-review`)**: a premise about how code runs rests on the line that builds it, not on a rule file; a cause is labelled `reproduced by replay`, `not reproduced` or `not replayable`; a check that something is absent from a log first shows that it can see a line that is there; a finished fix also names what else it changed; a worker takes no screenshot while a sign-in form can be on a person's phone, and reads what a tool removes at its end; a brief is checked against the tool before it goes out. The old and the new texts were run on 6 cases with 3 runs of each version: 5 rules better, 18 without a difference, 0 worse, and 4 rules without a case. Parts of other rules have no case either, and the report lists them. These are counts of runs of one model, not rates, and they say nothing about real sessions. The rules without a difference stay, and the report names them as candidates for deletion (`evals/results/2026-12-27-claim-evidence-rules/report.md`).
- **`test_suite_capabilities` names the capability that runs the tests of a Python project (`.agents/quality/python-quality.json`, `validate_python_quality.py`, `verify_polyglot_registry.py`)**: when the tests start in a script, the gate cannot see which test files the script runs. The optional list says which capability does, and the gate then adds no step `downstream_tests` to the profile `pr` and prints no note for a profile that runs the capability. A name that no capability has, a text in place of a list and a name twice are refused with the code `invalid_test_suite_capabilities`. This repository sets `["test"]`.
- **An epic gate says once which tests it did not run (`GATE_NOTE:`, `verify_polyglot_registry.py`)**: when a profile other than `pr` has no step `downstream_tests`, and test files import or name a changed module that no pytest command of the profile names, the compact output prints one `GATE_NOTE:` line after the checks, and the `warnings` of the provider carry the same text. The note names up to three files and says how many more, and it recommends `test_suite_capabilities` unless the project has set it. The verdict, the checks and the exit code stay as they were.
- **The brief for a worker names the file that the gate reads (`scripts/resume_context.py`, `lifecycle_runner.py`, `run_external_review.py`)**: the implementer brief has a block `TASK FILE AND CHECKS:` with the file under `.devtool/epic/` and the `red`, `verify` and `status` commands of `run_task_checks.py`, and the prompt of the lifecycle runner names that file and no longer the copy under `.devtool/features/`. `skills/dev-implementation/SKILL.md` now points a worker at `.devtool/epic/<epic_dir>/<task>.md`, no longer at `.devtool/features/task_*.md`. A task with the line `RED: n/a` gets no `red` command, a `MEASURE` row gets a `measure` command, a short task id and an epic name with hyphens lead to the right file, a task that exists only as a copy under `.devtool/features/` or its `done/` gets that copy in the block and in the commands (the brief looks for the file in the order of `finalize-slot`: the epic folder, then the copy), a file that is found nowhere is named as missing, and a repository without the kit gets the commands with `$D3NEXUS_KIT`. The briefs and the runner prompts for a fix plan, and the list entry in `review-triage.md`, use one text for the sections of a fix plan, which now asks for a verdict on whether the tag of a finding holds. A fixer changes only what a finding names, and no worker writes shared memory.
- **The `RED` tactic depends on the kind of task (`verification-rows.md`, `worker-execution-rules.md`, `gate4-semantic-integrity.md`, `writing-good-tests.md`)**: the Expect of a `RED` row names the assertion instead of `"ModuleNotFoundError"`, a new symbol needs a stub in every language, and real mutants run in two cases only. The reasons and measurements are in `docs/reports/2026-12-26-negative-proof-tactics.md`.
- **`land` deletes the Cargo `target/` of merged work (`skills/finishing-a-development-branch/resources/scripts/integrate_branch.py`)**: after a landing, the worktree of the landed branch and its slots that stay lose `target/`. The report lists each folder under `build cache` as `removed` or `kept` with the reason. A folder in use, a folder of an unmerged branch or of a worktree with changed tracked files, a link, and the `target/` of the main checkout stay. A failed deletion is a warning and does not undo the merge.
- **Setting up a worktree deletes the Cargo `target/` of merged worktrees that nobody uses (`scripts/worktree_gc.py`, `skills/dev-implementation/resources/scripts/bootstrap_worktree.sh`)**: the setup runs `worktree-gc --sweep-merged-targets <new worktree>` before the disk check, which prints `MERGED_TARGETS_REMOVED=<names>`. A worktree with changed or untracked files, in use, or with a build or a move of HEAD in the last six hours keeps its folder.
- **A release installs only committed files into Kiro and into the Claude Code cache (`scripts/install_kiro_power.sh`, `scripts/release.sh`)**: both programs copy the whole folder they install from, also what git ignores. The 1.49.0 installs therefore held five worktrees with unmerged code, 630 of 913 MB. The Kiro power now comes from an export of the release tag, about 100 MB, and the cache entry of the new version gets the same files. The script also installs the power by hand, from the last commit or from the tag you give it. A failed Kiro install is no longer silent. A release also installs or updates the power in every profile under `~/antigravity_homes` that has a Kiro folder of its own, also in a profile added later; before, only the real home and the profile that ran the release were updated.
- **A round of a review record ends at the next level-two heading outside a code fence (`run_external_review.py`, `critic_review.py`, `check_tasks.py`, `tasks_server.py`, `lifecycle_runner.py`)**: every program that reads or writes a record now agrees. A `## Post-Merge Review <date>` or `## Notes` section behind the last round no longer belongs to it: its findings do not block `check`, a decision for the round is not written into it, and a new design revision keeps it. Inside a round, use `###` headings, because findings below a `##` heading do not count.
- **The texts about cross-family review say what the runner does (`run_external_review.py`, `dev_config.py` and the skills)**: a load-bearing epic without a reviewer of another family gets one of the same family with a warning, and only `--strict-cross-family` stops it with exit `3`. Before, a warning of `dev_config.py` said that such epics fail closed. The list that exit `3` prints starts with `excluded families: ...`. A run without `--auto-quota` whose reviewer is of an excluded family starts with a warning. When no reviewer would be left, the programmer family is not excluded, and both programs say so.
- **No gate became stricter through the clearer messages of this release**: a check that passed before still passes, and the negative proof decides as before. The one exception is a review record with a `##` heading written by hand inside a round, as the entry above says.
- **No gate became stricter through the rules and messages about claims and evidence, except for one value and one kind of card**: a wrong `test_suite_capabilities` in a Python manifest is refused, as its entry says. A card that a person wrote by hand, with the label of the epic and no file in the epic folder, can now stop the readiness check after `render`: `render` keeps the card, the count of task mirrors no longer matches (`R1`), and readiness names the card. Before, `render` deleted such a card, so the count matched.

### Fixed

- **Targeted code fixes from Batch 3 observations (epic `obs_batch3_code_fixes`; section `73` of `scripts/verify.sh`)**: preserves Round 1 findings/decisions when diffs exceed `--diff-limit`, excludes `MEASURE` rows from review `Needs` pre-checks, strips preload/loader flags from `NODE_OPTIONS` in sandboxed reviewers with stderr tail reporting, and guides dirty checkouts to a clean linked worktree (`run_external_review.py`, `scripts/reviewer_sandbox.py`); permits `review_observation_dispositions.jsonl` in Gate 4 receipt rebind (`verify_polyglot_registry.py`); classifies CLI auth expiry separately as `auth_expired` and disables Claude auto-memory via `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` (`scripts/persona_config.py`, `scripts/agy_dispatch.py`); fixes visual companion `choice()` persistence (`helper.js`, `server.cjs`), prerequisite-epic `(new)` grounding (`check_task_contract.py`), `back_pressure.py` Gate 5 landed detection, thread-safe `lifecycle_runner.py` quota gate, `run_task_checks.py red --hold-back` recovery backups plus Condition 5 / `fix-planner` brief / `sweep-observations --list` out-of-task commits, `sys.path` isolation, root `ruff.toml` + scaffold warning, shared `tests/_changelog_helper.py` lookup, and cross-file `path.md#anchor` checks in `scripts/verify.sh` using `md_heading_anchor_py()`.
- **Landing-queue safety and post-merge hygiene fixes (epic `multi_epic_landing_queue` + `7e3d3a13`; `scripts/landing_queue.py`, `skills/sync-shared-contracts/resources/scripts/sync_contracts.py`, `skills/quality_check/resources/scripts/verify_polyglot_registry.py`, `scripts/verify.sh`)**: guards `pid_dead` against empty `/bin/ps` output, honors `PARKED_READY` `resume_priority` with a `4h` TTL (`PARKED_PRIORITY_TTL_SECONDS`) and non-inviting block messages, refreshes `LANDING` heartbeats and prevents duplicate post-merge `LANDED` side effects on token mismatch, excludes tags from named-ref checks, honors `core.hooksPath` in `install-hook`, removes `--all-rfcs` from the `sync_contracts.py` brief template, preserves `common_dir` in `_LandingQueueGateLink` when `state.json` is absent, and unsets `D3NEXUS_GATE_MIN_FREE_DISK_GB` / `D3NEXUS_GATE_MIN_FREE_MEMORY_GB` inside `scripts/verify.sh` and test env helpers so outer floors do not leak into child suites.
- **`render` keeps the cards of a person (`sync_task_status.py`, `check_epic_readiness.py`)**: `render` deleted every card of `.devtool/features/` and its `done/` that had the label of the epic and no file in the epic folder, also a card that a person had written. It now deletes a card only when git has a commit for its epic file, a side branch that was merged included, and prints `Removed stale copy: <path> (its epic file was last changed in <commit>)`. Every other card stays and is named: `Kept: <path> has the label of epic <epic>, but git has no record of it in the epic folder`, or `and git could not be asked` when git is missing or fails. Readiness names up to three such cards with three ways out: another epic label, a move into the epic, or deleting the card when it is the copy of a renamed task.
- **Downstream tests come from git (`verify_polyglot_registry.py`)**: the search for test files that import or name a changed module walked the folder tree below a list of folder names, so an ignored copy of the repository counted. It now takes what git tracks and the new files that git does not ignore, and walks the tree only when git is missing or fails. A file that is gone from the disk is no candidate, and a search that fails no longer stops the gate: it ends with the verdict of its own checks and prints no `GATE_NOTE:`.
- **The runner no longer mixes the briefs of two slots (`lifecycle_runner.py`, `scripts/resume_context.py`)**: the runner caught each brief by redirecting the stdout of the whole process, so two slots that built their prompts at once could swap them, and a slot could get the brief of another task. `resume_context.py` now has `render_handoff_prompt`, which returns the text of a prompt; `emit_handoff_prompt` prints that text as before, and the runner uses the returned text. The printed output does not change.
- **A stopped run says how to get more (`scripts/safe_command_runner.py`)**: the `KILLED:` line for the time limit and for the memory limit goes on with `This is a limit of the runner, not a test failure.`, the highest memory seen, and the command that raises the limit, `python3 <runner> --profile <profile> --wall-timeout-secs <seconds> -- <command>` or `--max-pgid-rss-mb <megabytes>`. The exit codes `124` and `137` stay.
- **Replay accepts a `RED` row that waits for its stub (`replay_task_text.py`, `check_epic_readiness.py`)**: `--replay` runs the `RED` row of a task with literal patches before any stub exists, so it refused an Expect that names the assertion. The designer had to write a weak Expect, and a forgotten Python stub then passed the `RED` run without a mark. Replay now accepts a failure at a missing symbol (pytest, Node, Vitest) or a failed load or build (Cargo, Dart, Flutter, Swift, Gradle) and reports an `R8 NOTE`; a row that passes and a crash of existing code are still refused, and a fault of the test fails at `GREEN` at the latest. In Node (also `tsx --test`) and Vitest the test itself or one of its helpers must use the missing name; a missing constant, a name at the top of the test file and a spy on a missing method count too. The report `docs/reports/2026-12-26-negative-proof-tactics.md` lists the limits.
- **Replay runs the `RED` row of a test in every stack (`replay_task_text.py`)**: `--replay` had its own, narrower rule for test files. It took a test beside its source (`src/x.test.ts`), in Flutter `test/`, Kotlin `src/test/` or Swift `Tests/` for product code, dropped the `RED` row without a message and accepted a test that passes before the change. It now uses the test-path rule of the other gates, with the test globs of the repository manifests. An epic that passed `--replay` before can now fail there; a task whose product is itself a file in a test folder needs `RED: n/a`, because Gate 4 reports it as `NOT_PROVEN` too. A new package or test target can bring its first test: a refused row runs again with the patched manifests (`Package.swift`, `pubspec.yaml`), unless its tests ran and passed. When no literal patch changes a test file, an `R8 NOTE` names each `RED` row that replay did not run. A task that leaves such a new test to the implementer is now skipped with the reason; it failed at `GREEN` before.
- **A task that replay skips for its environment still changes the product (`replay_task_text.py`)**: when the `RED` row lacked a device or a tool, the product patches of the task were not applied. The next task then did not find its text, and `check_epic_readiness.py --replay` ended with a traceback. The patches are now applied, and a text that no task provides is an `R8 FAIL`.
- **`verify-tier` lists the changed tests of every stack (`integrate_branch.py`)**: `changed_test_files` had its own rule and left out `.mjs`, `.cjs`, `.mts` and `.sh` tests, and Dart and Kotlin files in `test/` folders. A branch could then look as if all its tests had run. It now uses the test-path rule of the other gates, with the test globs of the repository manifests. Data files and documents in test folders stay out of the list.
- **The tasks dashboard counts an epic from its own checkout (`skills/check-tasks/resources/scripts/check_tasks.py`)**: an epic that existed only in its worktree showed `0/15` while another epic was the active one. Task status, task counts, history and the card now come from the checkout on `epic/<slug>` or `feat/<slug>`, then from the worktree named after the epic, then from the primary checkout; slot worktrees and detached drafts are never read.
- **A quality run shows on one card only (`tasks_dashboard.html`, `check_tasks.py`)**: the card of the active epic showed every run of the repository, and a card without a worktree printed a path that did not exist.
- **Finished and forgotten specs leave Doing (`check_tasks.py`, `scripts/_state_envelope.py`)**: a spec or session note with no worktree moves to Pending after 48 quiet hours, and Resume keeps it in Doing. One whose `fix/` or `feat/` branch is merged into the base shows `Merged, not closed`; the dashboard never marks it done.
- **A new worktree no longer rebuilds crates whose build script watches a folder (`scripts/_worktree_storage.py`)**: seeding copied the time of every unchanged source file but not of the folders, so `rerun-if-changed=migrations` rebuilt the crate and everything above it. A folder now gets the time of the base when both sides list the same names.
- **`test_mrtr_hp_03` no longer fails on a busy host (`tests/test_mrtr_prompts_and_symmetry_integration.py`)**: the test wrote its result file more than 5 s before the last commit when the host was slow, and the review then rightly refused the file as stale.
- **The documented Kiro command works again (`README.md`, `RELEASE_NOTES.md`, `scripts/release.sh`)**: they named `kiro-cli powers install <url>`, but `kiro-cli` takes a catalog name or a folder and refuses a URL. They now name a clone and `scripts/install_kiro_power.sh`.
- **`AGENTS.md` of the Kiro power is a file**: Kiro had turned the link into one that points at the checkout it was installed from.
- **Test suites of two checkouts no longer take each other's ports (13 suites in `tests/`)**: about 30 places looked for a free port from a fixed number and opened it later, or used one fixed number. The system now assigns the ports. Four of the suites, each run twice at the same time, failed in 27 of 48 runs before. `tests/test_test_ports.py` refuses a new fixed port.
- **Readiness names the cause of a failed check (`check_epic_readiness.py`)**: an `R1 FAIL` line of the contract check and of the scenario coverage gives the number of problems, the first one and the command that lists all; the line of the execution order gives the first problem and the command. An example: `3 problems; first: <problem>; all: python3 ... check_task_contract.py --design ...`. Before, it quoted the last line of the check, which could be a warning.
- **The compact gate shows only logs of the current run (`verify_polyglot_registry.py`)**: a check that had not run could show the log of an earlier one. It now shows its own reason, such as `skipped_after_failure: clippy`.
- **A quota reason names every window that blocks, with its own reset time (`run_external_review.py`)**: `5H`, `7D`, `Argon`, `claude5h`, `claudeWeekly` or `monthly`. Before, an exhausted account could name the reset of a window that was not empty. A window without a time says `reset unknown`.
- **Four cases that are no defects no longer fail (`check_task_contract.py`, `result_reports.py`)**: a long file that another task of the epic creates needs no line anchor; a pytest name with brackets in its parameter is no duplicate scenario id, also not for the done gate; a new test file beside one Playwright test is a browser test only when more than half of its neighbours are; and a script test that Vitest, Jest or `node --test` runs, or that names `@playwright/test` only in a comment or string, is not asked for `--repeat-each=3`.
- **The tasks dashboard shows the raw output of a review round (`tasks_server.py`, `check_tasks.py`)**: lines inside code fences were left out. A verdict or another field that a fence quotes no longer counts for the round.

### Added

- **Per-repository landing queue, ordering advisor, and opt-in hooks (epic `multi_epic_landing_queue`; `scripts/landing_queue.py`, `bin/d3nexus`)**: adds `d3nexus landing-queue <status|enqueue|claim|set-state|park|release|remove|reorder|pin-base|advise|install-hook>` storing state under `<git-common-dir>/d3nexus/landing-queue/` (`queue.lock` + `state.json` + `pins/<epic>.json`) shared across all worktrees and profiles. Supports `SYNCING`, `VERIFYING`, `AWAITING_OWNER` (`55 min` TTL auto-parking to `PARKED_READY`), `LANDING`, crash recovery via kernel `flock` and PID/start-time checks, owner-only `reorder`, a read-only deterministic overlap-only `advise` command, and opt-in chained `pre-commit` / `pre-merge-commit` hooks.
- **Machine-wide heavy-gate turn lock (epic `multi_epic_landing_queue`; `skills/quality_check/resources/scripts/_host_heavy_semaphore.py`)**: serializes heavy `epic` / `release` gate runs across repositories and profiles via `<real_home>/.d3nexus/locks/heavy_gate_turn.lock`.
- **Landing-turn enforcement and certified-receipt check in `integrate_branch.py land` (epic `multi_epic_landing_queue`; `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py`)**: verifies the active queue turn under `queue.lock`, guards against TOCTOU base movement, requires `landing_certified: true` (`base_mode: "branch"`) on `gate4_receipt.json`, and marks `LANDED` + updates `pass_over_count` while releasing the turn.
- **Two-phase contract acknowledgement guards and Obs `2533` / `2534` / `2629` fixes (epic `multi_epic_landing_queue`; `skills/sync-shared-contracts/resources/scripts/sync_contracts.py`)**: adds `--allow-on-base` for Unit 0 contract landings on base branches, `pre_acknowledged_live_snapshot` proof handling, and stale-snapshot reference warnings.
- **Section `74` of `scripts/verify.sh` registers the nine `test_mlq_*.py` suites (epic `multi_epic_landing_queue`)**, alongside section `72` (`obs_batch2_docs_hygiene`) and section `73` (`obs_batch3_code_fixes`).
- **`check-conflicts` asks git who else works on the same files (`sync_task_status.py`)**: notes name unmerged local branches with a commit of the last 14 days or with a worktree, and worktrees with uncommitted changes, also worker slots of other epics. `check-conflicts --files <path>...` does the same before an epic exists, and `dev-brainstorming` runs it before it proposes. Exit `1` still means a conflict with an active task; notes keep exit `0`, and they are now printed with a conflict too. A tracked plan under `docs/superpowers/plans/` without a change in 14 days gives no note any more. `--json` adds `branch_overlaps`, `worktree_overlaps` and `notes`.
- **`dev_config.py review --epic <epic_dir>` names the reviewers of one epic (`dev_config.py`, `critic_review.py`)**: the design family comes from the `Design model` of the HLD, else from the architect binding, and `Excluded families:` gives the source of each. A `Code review:` line follows when a code review excludes the programmer family as well. The runner, the critic module and this command use one rule, and Gate 2 quotes the `Excluded families:` line. `--json` adds `excluded_families` and `code_review`. Without `--epic` a line says that the design family comes from the architect binding.
- **`dev_config.py quota-check --review` says before a review whether a reviewer can start**: one line for each provider of `review.provider_priority`, `OK` or `INSUFFICIENT [<reason>]`, as the preflight of the runner answers. Exit `0` when at least one can run, else `2`; `--json` gives the same answer. It starts no reviewer, but like a review it may renew a stored Claude login. It cannot be combined with `--personas`.
- **A RED run whose test file did not load is marked (`run_task_checks.py`, `audit_epic.py`, `prove_epic_tests.py`, `resume_context.py`)**: the row passes as before, its evidence gets `red_kind: "load-failure"`, and `red` and `status` print `RED_KIND: load-failure (V1): ...`. A load failure is weak evidence and is not equal to a failed assertion. The Gate 4 audit lists such rows under `RED by load failure`, the negative proof adds `load failure` to its row, and the task reviewer is asked why each scenario would fail without the change. The kit reads the reports of Cargo, pytest, Node (also with flags before `--test`), Vitest, Dart/Flutter, Swift and Gradle. A Node test that prints a `SyntaxError:` stack and ends its own process with exit code 1 is marked too. For a new symbol of a compiled language, a stub that returns a wrong value gives the stronger RED run.
- **The design check warns about a test file whose scenario ids the done gate never reads (`check_task_contract.py`)**: a task covers a Tier A scenario and runs the file in a `RED` or `GREEN` row, but no `TIER-C` row runs it. The exit code does not change.

### After updating

Refresh the installed plugin in Claude Code, Antigravity, Codex, and Kiro CLI, then reload the IDE window or start a new CLI session so `1.50.0` skills, hooks, and `d3nexus landing-queue` load.

- Heavy `epic` and `release` gates now take a machine-wide turn lock (`<real_home>/.d3nexus/locks/heavy_gate_turn.lock`) and check an automatic free-disk floor before starting (`10.0 GiB` solo, `20.0 GiB` when another heavy step holds a slot). Larger or smaller repositories can set `"gate_min_free_disk_gb"` (and optionally `"gate_min_free_memory_gb"`) in `.agents/quality/check_quality.json` (for example `20.0` for cold Rust coverage; this kit sets `5.0`); `D3NEXUS_GATE_MIN_FREE_DISK_GB` / `D3NEXUS_GATE_MIN_FREE_MEMORY_GB` override per run.
- Use `d3nexus landing-queue status` to inspect the active heavy-gate holder and per-repo landing queue; run `d3nexus landing-queue install-hook` only in repositories where you want opt-in local `pre-commit` / `pre-merge-commit` turn checks.
- Pre-Review Gates may pin a base commit with `d3nexus landing-queue pin-base --epic <slug>` (`base_mode: "pinned"`, `landing_certified: false`); final Gate 4 before `integrate_branch.py land` must run against the live base branch (`base_mode: "branch"`, `landing_certified: true`).
- Unit 0 contract acknowledgements on base branches now require explicit `--allow-on-base` in `sync_contracts.py ack`.
- `d3nexus check-exposure --staged` and `--base <ref>` now fail on newly added host profile names (`E3`); existing baseline files remain warnings.

### Known limitations

- **Landing queue is local and opt-in for direct commits**: `integrate_branch.py land` enforces the queue turn unconditionally, whereas direct commits/merges on the base branch are checked only when `d3nexus landing-queue install-hook` is installed; there is no server-side remote branch protection.
- **No daemon or auto-merge**: `AWAITING_OWNER` auto-parks to `PARKED_READY` after `55 min`, and `resume_priority` expires after `4h` (`PARKED_PRIORITY_TTL_SECONDS`). The queue never auto-acknowledges contracts, approves gates, merges, or pushes.
- **Unchanged outside scope**: `D3Nexus` project manifests/tests, sibling-worktree `sync_task_status.py` writes (Obs `2619`), task amendment propagation (Obs `2636`), and flaky-test reruns / LCOV preservation (Obs `2628`) are not changed in this release.
- **Baseline E3 files**: pre-existing tracked files carrying host profile identifiers still emit `WARN E3` on full-tree scans; only newly added lines in `--staged` / `--base` fail.
- **From `1.49.0`**: the limitations listed there stay unless addressed above (for example, `scripts/verify.sh` now waits on the heavy queue, and parallel epic landings are now serialized by `d3nexus landing-queue`).

---

## 1.49.0 — 2026-12-26

Lets the quality gates of several repositories share one machine, reports a failed step when it fails instead of at the end of the run, and keeps the verdicts of task reviews so that their quality can be measured.

### Added

- **A gate run reports each step when it ends, a step that hangs, and the runner's own end (`skills/quality_check/resources/scripts/_gate_events.py`, `verify_polyglot_registry.py`, `skills/web-quality-check/resources/scripts/validate_web_quality.py`, `scripts/_process_safety.py`)**: `GATE_STEP: status=FAIL step=web-quality:ui_review elapsed=8.5s run_elapsed=41.0s log=<path> run=<id>` goes to stderr and to `build/quality/gate_events.log` at that moment, also with `--compact` and `--no-fail-fast`, between a `GATE_RUN: status=STARTED` and a final `GATE_RUN:` line. Before, a step that failed after eight minutes became known when the last of 41 steps had ended. `GATE_STALL:` names a running step that wrote no log output and used almost no CPU for `--stall-after` seconds (default 300, `0` = off); it ends nothing, and a step that waits for a host slot is not reported. `--watch` follows the file and returns at the first failed, blocked or stalled step, at the end of the run, or when the runner is dead, silent or never started; `--watch-from <offset>` continues. Stdout, verdicts, receipts and exit codes of a run are unchanged. `dev-implementation` Phase 4 and `orchestration-roles.md` tell the Orchestrator how to follow a run and why no file may change before it has ended.
- **Heavy steps share the host by the cores they need (`skills/quality_check/resources/scripts/_host_heavy_semaphore.py`, `verify_polyglot_registry.py`, `_gate_events.py`)**: a slot records the cores of its step, and a step starts beside others only when the cores fit the host and at least 8 GB of memory and disk are free. A step that was never measured is charged 6 cores (`pytest` 4, `type_check` and `mypy` 2, `diff_coverage` 1). The runner measures each heavy step that passes, and a higher measured value is charged the next time. After ten minutes of waiting a free slot is enough, so small steps cannot hold a large one back for ever. `D3NEXUS_HEAVY_CPU_BUDGET` sets the budget. A Cargo step that starts alone gets the budget minus 2 jobs instead of 6.
- **`d3nexus heavy-run -- <command>` puts a command typed by hand into the same queue (`scripts/heavy_run.py`, `scripts/verify.sh`, `hooks/pre_tool_command_guard.py`)**: `verify.sh` uses it by itself. The command guard refuses a Cargo command for a whole workspace and names the command to run; one limited to a part of the workspace (`-p`, `--bin`, `--test`, `--manifest-path`) or one that compiles nothing is not touched. After `--max-wait` seconds (default 600) the command runs anyway, with low priority and four Cargo jobs.
- **A failed step says what competed for the host**: `GATE_STEP: status=FAIL` ends with `beside=`, `load=` and `short=` when other heavy steps ran, the load was above one per core, or memory or disk was short. `GATE_WARN:` reports short memory or disk at the start of a run. The verdict does not change.
- **The dispatch ledger keeps the verdict of a review, and `d3nexus tune` reports it (`scripts/_dispatch_answer.py`, `scripts/agy_dispatch.py`, `scripts/tune_lifecycle.py`)**: a dispatch whose answer names a `verdict` gets a `review` field in `.devtool/logs/dispatch_<epic>.jsonl` and in the printed result, with the verdict, the pass, the done gate, the reviewed commit and the number of blockers, observations and failures. Before, a line said only that the reviewer had run. `tune` adds `first_pass_reviews`, `first_pass_approved` and `first_pass_blockers`; its recommendations do not change.
- **Section `68` of `scripts/verify.sh` runs `tests/test_gate_step_events.py` and `tests/test_heavy_step_budget.py`.**

### Changed

- **The default number of host heavy slots is 4 instead of 2 (`_host_heavy_semaphore.py`)**: the core budget now decides how many steps run at once. A project that sets `host_heavy_concurrency` keeps its number.
- **Fast static capabilities run before the first heavy one (`skills/quality_check/resources/scripts/verify_polyglot_registry.py`)**: in every profile and for every provider, `format`, `lint`, `type_check`, `ui_audit`, `ui_review`, `style_audit`, `divergence`, `license`, `anti_stub`, `boundaries`, `security`, `pr_diff_audit`, `contracts` and `contract_diff` move to just before the first heavy capability when the manifest lists them after it; other capabilities keep their place, and a name that the manifest declares heavy does not move. With fail-fast, such a capability is therefore no longer skipped after a heavy one has failed. The set of capabilities a profile runs is unchanged. A manifest in which one of these reads the output of a heavy capability must declare it in `heavy_capabilities`.
- **The two document reviewer templates name their model (`skills/doc_quality_check/references/document-reviewer-prompt.md`, `skills/writing-plans/plan-document-reviewer-prompt.md`)**: a reviewer subagent that is started from them in Claude Code runs on `sonnet` and not on the model of the session.

### Fixed

- **Two dashboard suites no longer fail when they run beside each other (`tests/test_ltsp_dashboard_ui.py`, `tests/test_rsdh_tasks_dashboard_ui.py`)**: they looked for a free port from a fixed number and opened it later, so two runs could take the same one (`Address already in use`); the system picks the port now. The browser helper retries to remove its folder while Chrome still writes (`ENOTEMPTY`), also in three other suites.

### After updating

In an agent session, a Cargo command for a whole workspace is refused, and the refusal names the command to run: `python3 <kit>/scripts/heavy_run.py -- cargo test --workspace`, which is `d3nexus heavy-run --` on a `PATH` with the kit. Commands with `-p <crate>` run as before, and so do scripts and your own terminal.

A gate can now show `[waiting for host slot]` although fewer than four heavy steps run, because the cores of the machine are taken or less than 8 GB of memory or disk is free. `D3NEXUS_HEAVY_CPU_BUDGET=0` leaves only the number of slots as a limit. A project that sets `host_heavy_concurrency` keeps its number and can wait although the machine has room.

An older copy of the kit on the same machine keeps working beside this one: it knows slots 1 and 2 only and does not look at the cores, and each of its steps counts here as one that was never measured.

### Known limitations

- The larger number of jobs for a Cargo step that runs alone is an estimate. It was not yet measured on a large workspace.
- Waiting steps have no order. Within the ten minutes, small steps can overtake a large one.
- A step under about 45 seconds is never measured, and a measurement misses processes that ended between two samples. Both keep the default charge.
- The limit for memory is a fixed 8 GB of free memory, not the need of the step.
- Commands in your own terminal, containers and database servers are not in the queue.
- `verify.sh` is charged 6 cores when `VERIFY_SH_WORKERS` is not set, and can start more workers on an idle machine.
- A step that loops and uses the processor is not reported as stalled. A step that waits for the lock of another Cargo build can be reported although it only waits.

---

## 1.48.0 — 2026-12-26

Publishes five epics that were merged between 2026-12-24 and 2026-12-26, and the fixes made since `1.47.0`. It closes the observations an epic resolves when it lands, fixes confirmed defects from the observation log, and takes the keychain password, the live quota snapshot and real account addresses out of the tracked files (epic `account_exposure_hardening`). A dispatch now reports what its worker did: a run without an answer fails, a refused reviewer is not mistaken for a bad review, a slot is reported when it ends, unfinished work survives a forced reset, a worker that lost its supervisor is ended, and changed files are compared with `Allowed files` (epic `dispatch_truthfulness`). The base branch is now tested before the first task, the full profile runs before the first reviewer, and the done gate of a task applies the rules on scenario IDs and Playwright specs that the final gate applied alone (epic `gate_parity_round2`). Reviews by Kiro and Claude now run in a macOS sandbox with the known secret files removed from the review copy, a cleanup no longer removes a worktree that somebody uses, and `archive-done` and `land` touch one epic (epic `reviewer_isolation`). The tasks dashboard and the quota dashboard no longer answer other web pages.

### Added

- **`d3nexus keychain-rotate` changes the keychain password of every profile in one run (epic `account_exposure_hardening`; `scripts/keychain_rotate.py`, `bin/d3nexus`)**: without `--apply` it counts the profile keychains and changes nothing; `--apply` asks twice for the new password, changes every profile keychain, prints `rotated=<n> already=0 failed=0` and `updated <path>`, and replaces `~/.d3nexus/keychain_pass` only when no keychain failed. A keychain that already holds the new password counts as `already`, so a second run completes a partial one. Neither password is printed.
- **`d3nexus check-exposure` stops a tracked file that gains an address or a password written into a command (epic `account_exposure_hardening`; `scripts/check_exposure.py`, `scripts/exposure_allowlist.json`, `scripts/verify.sh`)**: it prints `path:line rule` for an address that is not on the allowlist of invented addresses (rule `E1`) and for a literal keychain password (rule `E2`), and a warning with the count of files that name a profile folder of the host (rule `E3`); the matched text is never printed. Section `63` of `scripts/verify.sh` runs the six suites of the epic, and one of them scans the kit itself, so every verify run, every gate and the release run the exposure scan.
- **`check-quota --render-dashboard` and `D3NEXUS_QUOTA_STATE_DIR` (epic `account_exposure_hardening`; `scripts/agy_quota.py`, `skills/check-quota/SKILL.md`)**: the first writes the dashboard page under the state folder and prints its path; the second moves the state folder away from `~/.d3nexus/quota_dashboard/`.
- **`## Observations Addressed` and `d3nexus obs-close-epic` close the observations an epic resolves (epic `observation_closure_loop`; `scripts/observation_log_tools.py`, `bin/d3nexus`, `skills/dev-brainstorming`, `skills/dev-designer`, `skills/finishing-a-development-branch`, `scripts/resume_context.py`)**: a spec and an HLD carry the section, whose body is `None.` or a table `Observation | Outcome | Still open` with the outcome `resolved` or `partial`; `dev-brainstorming` and `dev-designer` require it. `d3nexus obs-close-epic <epic_dir> [--base <branch>] [--dry-run]` reads the HLD with `git show <base>:...`. When its `Status` starts with `done`, it closes each `resolved` entry and appends a status note to each `partial` entry; for an epic that has not landed on the base it exits `2` and changes nothing. The finishing skill and the finish prompt of `resume_context.py` run it after `land` and print it for the pull-request path, and the `stage4-integrator` brief says the Orchestrator runs it. Before, the finish sequence only suggested a hand-written `--close-obs` list; `resume_context.py --complete --close-obs` is unchanged.
- **`d3nexus obs-check` reports a missed close and the age of a staged batch (`scripts/observation_log_tools.py`)**: it prints `  WARN landed epic <epic_dir> lists #<id> as resolved but it is open: run d3nexus obs-close-epic <epic_dir>` for each `Done` HLD under `.devtool/epic/` with an open `resolved` id, and `  WARN staged batch <date> is <n> days old` for each folder of `skill-updates/` beside the log. A second staged-batch line appears when a staged skill changed in git after the staging day. The lines never change the exit code.
- **Readiness and the epic audit read the table (`skills/dev-implementation/resources/scripts/check_epic_readiness.py`, `audit_epic.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`)**: the `R7` check warns for a missing section on a current HLD, fails for a malformed row and for an id that is in neither `observation-log/` nor `archive/`, and warns for an archived id unless the HLD is `Done`. `audit_epic.py` prints `OBSERVATIONS_ADDRESSED: ...` directly before `Result:` and writes `observations_addressed` to `build/quality/epic_audit.json`; the Gate 5 report shows the line.

- **`dispatch` and `dispatch-wave` take `--require-json` and `--allowed GLOB` (epic `dispatch_truthfulness`; `scripts/dev_config.py`, `scripts/agy_dispatch.py`, `scripts/_dispatch_answer.py`, `scripts/resume_context.py`)**: `--require-json` ends an answer without a JSON object as `no_summary` with exit code `1`; `--allowed` (repeatable) replaces the `Allowed files` list that a write run is checked against, and `dispatch-wave` passes both to every child. The dispatch commands of the prompts `resume_context.py --emit-prompt implement|cross-review|finish` end with `--require-json`; the implementer command also names `--task <task_id> --slot <n>`, and both write commands of `cross-review` name `--allowed <glob>`, because without a task or a list the scope check reports `not_checked` for each command that is copied from a prompt.
- **`scope_violation` reports a changed file outside `Allowed files` (epic `dispatch_truthfulness`; `skills/dev-implementation/resources/scripts/dispatch_scope.py`, `scripts/agy_dispatch.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`)**: after each write dispatch the kit compares a snapshot of the checkout taken before the run with one taken after it. A committed, uncommitted or new file outside the list ends the run as `scope_violation` with exit code `1`; the report holds `outside Allowed files: <path>` for each path and nothing is reverted. The result carries `scope` (`ok`, `violation`, `not_checked`) and `scope_note`, and a run without a list or with a failed snapshot is `not_checked` with the reason, never `ok`. The leased pool, the direct launch and the runner's own launch all check, also after a takeover by another profile.
- **`dispatch-wave` writes one line per slot when its worker ends (epic `dispatch_truthfulness`; `scripts/dev_config.py`)**: `[dispatch-wave] slot=<n> task=<task> exit=<code> status=<status> elapsed=<s>s log=<path>` goes to stderr at that moment, so the orchestrator reviews a finished slot before the slowest one ends. Stdout stays one JSON report.
- **A wave is checked against the disk before it starts, and `D3NEXUS_DISK_SLOT_GB` replaces the estimate (epic `dispatch_truthfulness`; `skills/dev-implementation/resources/scripts/wave_disk.py`, `scripts/dev_config.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`)**: the need of a slot is the size of the caches copied from the epic worktree times 1.25, minus what the slot has already built. `dispatch-wave` refuses the wave as `low_disk`, and the runner halts before it, when one slot does not fit above the free-disk floor; both warn when not all slots fit. `D3NEXUS_DISK_SLOT_GB` names the need of one slot in GiB, and `0` turns the estimate off; both callers use the same function.
- **A running worker has a record, and the next write dispatch ends an orphan (epic `dispatch_truthfulness`; `scripts/_worker_records.py`, `scripts/dev_config.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`)**: the record under `~/.d3nexus/workers/` (`D3NEXUS_WORKER_DIR` moves the folder) holds the process id and start time of the worker and of its supervisor, the checkout, epic, task and slot, and no profile name. A write dispatch into that checkout ends a worker whose supervisor is dead and whose start time still matches, and prints `ended orphan worker <pid>`; a record whose start time has changed is dropped with a warning and its process is left alone. When an orphan cannot be ended the dispatch exits `1` with `slot_busy`. `dispatch` and the runner take the same lock for a checkout.
- **A takeover after a quota limit is told what the earlier attempt did, and `--reuse-receipt-since <time>` skips a verified run (epic `dispatch_truthfulness`; `scripts/agy_dispatch.py`, `skills/quality_check/resources/scripts/verify_polyglot_registry.py`)**: the prompt of a write attempt that follows a quota limit starts with `RESUME NOTE`, which says when the earlier attempt ran, where its output is, and that results recorded since then for the current commit count. `verify_polyglot_registry.py --reuse-receipt-since <time>` (ISO 8601 with an offset) ends at once with the recorded pass when `build/quality/gate4_receipt.json` is not older than that time and fits the profile, the commit, the base, the code tree and a clean working tree; in any other case it prints `receipt not reused: <code>` and runs as usual. No normal brief names the option.
- **Section `64` of `scripts/verify.sh` runs the ten suites of the epic (epic `dispatch_truthfulness`; `tests/test_dtf_*_integration.py`)**: one of them, `tests/test_dtf_end_to_end_integration.py`, runs the commands as an orchestrator does: a wave with a finished, an empty and an out-of-scope worker, a lost worker whose saved work reaches the next one, and a takeover that is still checked against `Allowed files`.

- **`d3nexus base-gate` tests the base branch before Wave 1 (epic `gate_parity_round2`; `skills/quality_check/resources/scripts/base_gate.py`, `bin/d3nexus`, `skills/dev-implementation/resources/scripts/check_epic_readiness.py`)**: `d3nexus base-gate run [--base <ref>] [--epic-dir <name>] [--force]` runs the `epic` profile once on the base code without fail-fast, and `show` prints the stored result. A result belongs to a state of the code (`.devtool/` left out), is kept under `d3nexus/base-gate/` in the git common directory for seven days and one kit version, and is shared by the worktrees; two worktrees with the same code run one after the other. The first line is `BASE_GATE: PASS`, `BASE_GATE: RED <provider>:<capability>`, `BASE_GATE: UNKNOWN (<reason>)` or `BASE_GATE: NOT_CONFIGURED (<reason>)`. A red check needs an owner, the HLD line `Base gate owner: <provider>:<capability> -> task_NN` that names a task of the epic: without one the command exits `1`, and it exits `2` when the base cannot be read. Readiness prints `R11 FAIL` for the same case and `R11 NOTE` with the stored line otherwise. No gate takes the result as evidence.
- **`--mark-pre-review-complete` and `--finalize-pre-review --epic-dir <name>` split the gate before the review from the final receipt (epic `gate_parity_round2`; `skills/quality_check/resources/scripts/verify_polyglot_registry.py`, `skills/dev-implementation/resources/scripts/run_external_review.py`)**: the first marks a passing `epic` receipt with `pre_review_complete`, which no reader takes as passed. After a review that changed no code, the second runs `run_external_review.py check` and `audit_epic.py --require-proof` itself and only then sets `gate4_complete` on the new HEAD; it refuses with `gate4_incomplete`, `review_missing`, `review_check_failed: exit <n>` or `audit_epic_failed: exit <n>`. `--mark-gate4-complete` refuses the marked receipt (`pre_review_receipt: ...`), and the rebind takes complete receipts only.
- **`--repeat-each` and `(delete)` in the task list checks (epic `gate_parity_round2`; `skills/dev-implementation/resources/scripts/check_task_contract.py`)**: a new or changed Playwright spec in `Allowed files` needs a `GREEN` or `TIER-C` row that runs `playwright test` with `--repeat-each=3` or more; the row is accepted in a closed list of command forms (`playwright test`, behind `npx` or `npm exec --`, `node .../@playwright/test/cli.js test`, or behind `--test-cmd` of a wrapper script), and the finding names the file and the forms. A bullet marked `(delete)` names an existing file that a task only removes; it is not expected in the `TIER-B` row and needs no anchor, and condition 10 of the done gate fails while the file still exists. An epic past Gate 2 is not asked for the repeats.
- **`verify-tier` reports `base_behind`, and `land` stores the result for the next epic (epic `gate_parity_round2`; `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py`)**: `base_behind` is the number of commits on the base that the branch lacks, with a warning that asks for a rebase; the tier does not change. After a landing, `base_gate.py store` keeps the complete receipt as the result of the new base and `land` reports it in `base_gate` (`base-gate: stored`, `base-gate: no complete receipt`, `base-gate: the receipt covers other code than <base>`, `base-gate: a run for the code of <base> is in progress`, `base-gate: a newer result is stored` or `warning: not stored: <reason>`); the landing never waits for a base run and its exit code does not change.
- **Section `66` of `scripts/verify.sh` runs the nine suites of the epic (epic `gate_parity_round2`; `tests/test_gpr_*_integration.py`)**: one of them, `tests/test_gpr_end_to_end_integration.py`, runs the commands as an orchestrator does: an epic repairs a red base, passes the full gate, is reviewed, completed and landed, and leaves `BASE_GATE: PASS` for the next epic without another run; a repeated report still shows a second test with the same scenario ID; and a failure that only the `epic` profile sees stops the epic before a reviewer starts.

- **Kiro and Claude reviews run in a macOS sandbox (epic `reviewer_isolation`; `scripts/reviewer_sandbox.py`, `scripts/reviewer_sandbox.sb`, `skills/dev-implementation/resources/scripts/run_external_review.py`)**: `reviewer_sandbox.py` starts the CLI under `sandbox-exec` with a private temporary folder, the real home and an environment without the variables that carry a secret (a name that ends in `TOKEN`, `SECRET`, `PASSWORD`, `PASSPHRASE`, `PASS`, `PAT`, `API_KEY`, `ACCESS_KEY`, `PRIVATE_KEY`, `CREDENTIALS`, `DATABASE_URL` or `DSN`; the login variables of the CLI itself are kept). The reviewer can write only into its review copy. Keychains, SSH, GPG, cloud and registry logins, shell history, browser profiles, `~/.d3nexus` and the state of the other agent CLIs are closed, and so are the ways to start a program outside the sandbox (`open`, `osascript`, `launchctl` and the sockets of Docker, tmux and the SSH agent). Connections to the own machine are refused too, because a local server can start a program outside the sandbox. When the sandbox cannot start, the provider is skipped with `sandbox unavailable: <cause>` and the next one is asked; no option turns this off. The record of a review gains the line `- **Sandbox**:`, which reads `sandbox-exec` for Kiro, `sandbox-exec; open: login keychain` followed by the kept login variables for Claude, and `provider limits` for Codex and Antigravity, which are not sandboxed. **What stays open:** the network, except for connections to the own machine, so what a reviewer can read it can also send away; the clipboard; the login of the CLI (Claude logs in through the login keychain, and `KIRO_API_KEY` and the Claude login variables `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN` and `CLAUDE_CODE_OAUTH_TOKEN` stay when they are set); and the source code, which every provider receives. A list of closed places never proves that a secret is unreachable, and Apple marks `sandbox-exec` as deprecated.
- **Known secret files leave the review copy before any reviewer starts (epic `reviewer_isolation`; `scripts/reviewer_sandbox.py`, `skills/dev-implementation/resources/scripts/run_external_review.py`)**: after the checks of the epic and before the first reviewer, the runner removes every untracked file or folder of the copy whose name is on one list: `secureFiles`, `.env` and `.env.*` (not the example files `.env.example`, `.env.sample`, `.env.template` and `.env.dist`), `.envrc`, `key.properties`, `keystore.properties`, `local.properties`, `*.xcconfig`, `google-services.json`, `GoogleService-Info.plist`, `*.jks`, `*.keystore`, `*.p12`, `*.p8` and `*.mobileprovision`. This holds for all four providers; a symlink is removed and never followed, tracked files stay, and the review stops when a listed file cannot be removed. The record has `- **Secrets**: <n> removed by name; not searched: <folders>, files and output of the checks`, or `none copied` for a copy made without caches. **What stays open:** no file is read for its content, so a secret that a check or a build copied into a cache, a report or the output of the checks is not found.
- **A printed read-only command for Kiro starts the sandbox, and both dispatchers use it (epic `reviewer_isolation`; `scripts/agy_dispatch.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, `scripts/dev_config.py`, `scripts/resume_context.py`)**: `dev_config.py resolve <persona> --format argv --mode read-only` and the briefs of `resume_context.py` print `python3 <kit>/scripts/reviewer_sandbox.py -- kiro-cli chat ...` for a persona bound to Kiro; a write command and the other CLIs are printed as before. `reviewer_sandbox.py [--copy <folder>] -- <command>` runs a command under the same rules and ends with its exit code, or with `126` and `reviewer_sandbox: <reason>` when it cannot start. A missing program is named as `CLI binary '<name>' not found on PATH`, and a dispatch that ends with `InvalidModelError` or "is not available" is `model_unavailable`, so it is reported as a provider problem and not as a failed task.
- **`kiro-sol` is in the catalogue, and Kiro is ready only when it offers the bound model (epic `reviewer_isolation`; `scripts/personas.default.json`, `scripts/agy_quota.py`, `scripts/dev_config.py`, `skills/dev-implementation/resources/scripts/run_external_review.py`)**: `kiro-sol` is `gpt-5.6-sol` with the efforts `low`, `medium`, `high` and `xhigh`, and it is in no preset, so the shipped defaults do not change. `dev_config.py quota-check` and the reviewer preflight ask Kiro for its models once per run (`offeredModels` in the quota data) and skip a provider whose bound model is missing with `model not offered: <id>`; when Kiro does not say, the credits decide as before. A stored Claude login that ends before the time limit of the review is renewed outside the sandbox first, and Claude is skipped with `login ends during the review and could not be renewed` when that fails; no stored login does not skip Claude.
- **`archive-done` takes `--epic-dir` or `--all`, `land` keeps the ledger rows of other epics, and `restore-ledgers` returns rows that a landing left aside (epic `reviewer_isolation`; `skills/dev-implementation/resources/scripts/sync_task_status.py`, `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py`, `skills/finishing-a-development-branch/resources/scripts/_ledger_set_aside.py`)**: `archive-done --epic-dir <name>` archives that epic only and `--all` archives every finished epic as before; with neither it archives the epic of the current `epic/<slug>` branch, else the only finished epic, and with several finished epics it lists them and exits `1`. `land` sets the uncommitted rows of `.devtool/*LEDGER.md` in the main checkout aside, merges, and puts the rows back as uncommitted rows, so the landing commit holds the rows of its own epic only. It does so when only ledger files collide, nothing is staged and the uncommitted change only adds rows; in every other case it refuses with exit `3` as before and names the condition. A set-aside under `<git common dir>/d3nexus/ledger-set-aside/` that a kill or a failed put-back leaves behind makes the next `land` refuse with `run restore-ledgers --base <base>`, and `integrate_branch.py restore-ledgers --base <base>` adds the rows that are missing without copying the saved file over the current one. `restore-ledgers` refuses a folder whose landing still runs and names its process number. `rebase --strategy merge` writes the subject `[<EPIC>] Merge <base> into <branch>`.
- **A worktree in use is not removed, and `worktree-gc` takes `--quiet-hours` (epic `reviewer_isolation`; `scripts/_worktree_usage.py`, `scripts/worktree_gc.py`, `skills/dev-implementation/resources/scripts/manage_worker_pool.py`, `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py`, `skills/check-tasks/resources/scripts/tasks_server.py`)**: one function asks `lsof` and `ps` whether a process has its working directory, an open file or its program file inside the worktree, or names its path on its command line; paths are compared part by part, so `epic-slot-1` is not taken for `epic`. The pool `cleanup` (also with `--discard-unmerged`), the landing, `worktree-gc` and the dashboard ask last, before the removal, and keep a worktree in use: the pool report has `preserved_in_use` and prints `Preserved slot(s) in use: <branch>: in use by <pid> (<program>)`, `worktree-gc` reports `IN_USE_PROTECTED`, and the dashboard lists `skipped_in_use` when an epic is cancelled. `worktree-gc` also keeps a worktree whose HEAD moved within 6 hours (`HEAD moved <n> min ago`); `--quiet-hours <hours>` changes the period and `0` turns it off for one run. When `lsof` or `ps` gives no usable answer, the worktree is kept with `cannot check: <cause>`, and an idle build daemon counts as a user. No option removes a worktree in use. **What is not seen:** open files of other users, a job that uses the worktree only through an environment variable after the quiet period, and a program that starts between the last question and the removal.
- **Section `67` of `scripts/verify.sh` runs the eleven suites of the epic (epic `reviewer_isolation`; `tests/test_rvi_*_integration.py`)**: one of them, `tests/test_rvi_end_to_end_integration.py`, runs the commands as an agent does: a Kiro review in the sandbox whose stand-in reviewer tries to write into the main checkout, `archive-done --epic-dir`, a commit and `land`, beside a second finished epic that has an uncommitted row in the ledger of the main checkout.

### Changed

- **Rust repositories share one compile mode (`scripts/_worktree_storage.py`, `skills/rust-quality-check`, `skills/setup_quality_check`)**: the cache environment reads `build.incremental` from `.cargo/config.toml`, so sccache is also used when only the file turns incremental compilation off. `warm-base` ignores a `CARGO_INCREMENTAL` of the shell when the repository sets the mode, and a cloned `target/` leaves `incremental` behind when the mode is off. The default sccache limit is 20G instead of 40G. `validate_rust_quality.py` warns unless `.cargo/config.toml` sets `[build] incremental = false`. The rules are in `skills/rust-quality-check/references/rust-build-cache.md`, with two templates.

- **The keychain password is read from `AGY_KEYCHAIN_PASS` or `~/.d3nexus/keychain_pass`, and a profile whose keychain stays locked shows `AUTH NEEDED` with the reason (epic `account_exposure_hardening`; `scripts/keychain_secret.py`, `scripts/agy_quota.py`, `scripts/remediate_profiles.py`, `skills/refresh-session`, `skills/audit-account-block`)**: no script holds the password as a literal any more. When neither source is set, a profile is reported as not configured and no password dialog opens.
- **The quota dashboard keeps its state in `~/.d3nexus/quota_dashboard/` (epic `account_exposure_hardening`; `scripts/agy_quota.py`, `scripts/model_discovery.py`, `skills/refresh-session`, `skills/check-quota`)**: the page under `skills/check-quota/resources/dashboard/` is no longer rewritten by a refresh and no longer changes in git.
- **The account audit reads the host address from `AGY_HOST_EMAIL` or `~/.d3nexus/host_email` (epic `account_exposure_hardening`; `skills/audit-account-block/resources/scripts/audit_account_block.py`)**: the audit and its tests no longer hold a real account address.
- **Review records hold `pool` and counts per reason (epic `account_exposure_hardening`; `skills/dev-implementation/resources/scripts/run_external_review.py`, `skills/cross-model-review`, `skills/principal-review`)**: `- **Profile**:` is `pool` for a named `agy` pool profile and `default` otherwise, and `- **Skipped**:` writes the pool profiles as `<n> agy pool profiles (<count> <reason>, ...)` and keeps the text of every other entry. The profile that ran and the full list per candidate go to `<kind>_<time>_<pid>.candidates.log` under the git-ignored `build/reviews/`; the ad-hoc output keeps the names. A record written before this change keeps its names.
- **`d3nexus obs-close --status actioned|declined|superseded` keeps the parked condition (`scripts/observation_log_tools.py`)**: `obs-close` always wrote `actioned`, and an entry resolved as declined or superseded was edited by hand. Closing an entry that was `parked` now prints `note: #<id> was parked until: <condition>` and stores the condition in the resolution, because `parked_until` must be empty for a resolved status. It was lost before.
- **`scripts/verify.sh` picks a default worker count from the host load (`scripts/verify.sh`, `skills/quality_check/references/gate4-speed-guide.md`)**: with `VERIFY_SH_WORKERS` unset, the suites get the CPU count minus the 1-minute load average, and at least `2` workers. The default was one worker per CPU, which made timing tests fail on a loaded host. An explicit `VERIFY_SH_WORKERS` is used as given.
- **`scripts/verify.sh --quiet` ends a failed run with every failed suite**: after the detail of each failure it prints `Failed suites (<n>):` and one `FAIL [§<section>] <path>` line per suite, so the 25-line log tail of the quality gate names all of them.
- **`check_epic_readiness.py` relays every design-check warning (`skills/dev-implementation/resources/scripts/check_epic_readiness.py`)**: each `warning:` line of `check_task_contract.py --design` becomes an `R1 WARN` line. Readiness relayed only the lines that mention `scripts/verify.sh`, so the other design warnings were dropped. `check_task_contract.py` now prints every warning with the `warning: ` prefix on stderr; three of them (the `review_tier` skip on a high-risk label, the multi-crate Rust `--test` target and the heavy Tier C2 command) had none and were dropped too. One warning stays out: `executable <name> not found on PATH` describes the host, and readiness must give the same result on every machine. An epic that passed with `0 WARN` can now show warnings; the verdict does not change.

- **A slot reset and the start of the pool end an orphan first and refuse a slot in use (epic `dispatch_truthfulness`; `skills/dev-implementation/resources/scripts/manage_worker_pool.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`)**: `sync`, `init` and the runner's pool start take the lock of the checkout, end an orphan, and stop with `SLOT_BUSY` when a live dispatch holds the slot or the orphan survives. A reset ran `git reset --hard` and `git clean -fd` without a look at the lock, so it could hit a worker that was still writing.
- **The skills say what to do with each dispatch result (epic `dispatch_truthfulness`; `skills/dev-implementation/SKILL.md`, `skills/dev-implementation/references/worker-execution-rules.md`, `skills/dev-config/SKILL.md`, `skills/dev-lifecycle/references/orchestration-roles.md`, `skills/cross-model-review/SKILL.md`)**: a reviewer that answers nothing is dispatched once more, never the implementer; `no_output` of a write worker is inspected and not repeated; `no_summary` is judged from the report; `scope_violation` is decided path by path; `slot_busy` is waited for without removing the lock file; and saved work is brought back with `git merge --squash`. The dispatch commands end with `--require-json`, the fixer command names `--allowed <glob>`, and the text of the wave names the stderr line of a slot. A refused `agy` reviewer is recorded as `permission_denied_plan_mode`, and under `--auto-quota` the next candidate runs.
- **Every test gets its own lock and worker folders (epic `dispatch_truthfulness`; `tests/conftest.py`)**: the shared fixture sets `D3NEXUS_LOCK_DIR` and `D3NEXUS_WORKER_DIR`, so no test takes a lock or reads a record of the host.

- **The runner tests the base before Wave 1 and runs the full gate before the review (epic `gate_parity_round2`; `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, `skills/dev-implementation/resources/scripts/run_external_review.py`)**: Stage 3 runs `base-gate run` first and halts with `BASE_GATE_RED` for a red check without an owner; a base that cannot be read prints `BASE_GATE: UNKNOWN (<reason>)` and the run goes on. `run_gate4(pre_review=)` replaces the `profile` argument: the gate before the review runs the full `epic` profile, marks the receipt `pre_review_complete` and writes no ledger entry. Round 1 of a review needs a passing `epic` receipt of HEAD (`no passing epic quality receipt for HEAD` for a `pr` receipt). A review without code changes is completed with `--finalize-pre-review` and goes to Gate 5 without a second full run; when the review changed code, Gate 4 runs in full.
- **The done gate refuses one scenario ID on two tests, and a contract acknowledgement keeps the RED proof (epic `gate_parity_round2`; `skills/dev-implementation/resources/scripts/task_contract.py`, `result_reports.py`, `audit_epic.py`)**: condition 6 prints `<ID>: duplicate scenario ID tagged on <n> distinct test cases` with the test names, by the rule that `check_bdd_traceability.py tests --results` already used (now `result_reports.duplicate_cases`); repeats and parametrised cases of one test count once. Condition 5 accepts a commit of `.agents/contract_sync.json` between `RED` and `verify`, alone or with files under `.devtool/`. The audit line of an amended test names the base lines that changed.
- **The skills name the new step, the new mark and three routes of Stage 3 (epic `gate_parity_round2`; `skills/dev-implementation`, `skills/quality_check`, `skills/dev-lifecycle`, `skills/cross-model-review`, `skills/finishing-a-development-branch`, `skills/principal-review`, `rules/CRITICAL_RULES.md`, `README.md`)**: the step before Wave 1, `--mark-pre-review-complete`, `--finalize-pre-review` and `base_behind` stand where an agent acts on them, and the table of commands in `README.md` gains `d3nexus base-gate`. A fixer that needs a new `(amend)` bullet returns `BLOCKED` and Role 2.1 writes the bullet before a fixer starts again, a contract acknowledgement may be committed between `RED` and `verify`, and a blocker that contradicts a frozen fact goes to Role 2.1 before any fixer is dispatched. The design asks four more questions: exact file sets, old values of a changed rule, the scope of a check, and comparison experiments.

- **No test reads the agent pool, the profiles or the keychain of the host (epic `reviewer_isolation`; `tests/host_guard/security`, `tests/conftest.py`, `scripts/verify.sh`, `skills/check-tasks/resources/scripts/check_tasks.py`)**: `tests/host_guard/security` is a stand-in for the keychain tool that writes one line to a log, never starts the real tool, and fails. The shared fixture puts it first on `PATH` and fails the test that called it, and `verify.sh` does the same for the suites that run with `unittest` (`D3NEXUS_HOST_GUARD_LOG`): a suite with an entry in the log counts as failed even when its own tests pass. `D3NEXUS_AGY_POOL_HOME` moves the home of the agent pool that the dashboard reads, and the fixture points it at an empty folder.
- **A review copy has a marker that proves it is dead, and the next reviewer gets a fresh copy (epic `reviewer_isolation`; `skills/dev-implementation/resources/scripts/proof_workspace.py`, `scripts/_worktree_usage.py`, `scripts/worktree_gc.py`)**: the marker names the owner by process number and start time, and the review start and `worktree-gc` remove a copy by this one rule. A copy is emptied first and its marker and `.git` go last, so a kill leaves either a copy with a marker that the next run removes or a copy without a secret file. A folder `*-review-<number>` whose number belongs to a running process stays. After a sandboxed reviewer ends without a verdict, the next reviewer gets a copy with new caches and a new removal of secret files, and the review stops when the old copy cannot be removed. The review also stops when a program still uses the old copy. An older kit judges a marker with the new field by the process number, as before.
- **The skills and the two reviewer instruction files name the new commands and reasons (epic `reviewer_isolation`; `skills/finishing-a-development-branch/SKILL.md`, `skills/dev-implementation/SKILL.md`, `skills/dev-lifecycle/references/orchestration-roles.md`, `skills/quality_check/references/gate4-speed-guide.md`, `skills/cross-model-review/SKILL.md`, `skills/principal-review/SKILL.md`, `skills/dev-config/SKILL.md`, `skills/dev-implementation/references/external-review-prompt.md`, `skills/principal-review/references/principal-review-prompt.md`, `scripts/resume_context.py`)**: the finish skill and the Stage 4 brief use `archive-done --epic-dir <epic_dir>` and name `restore-ledgers`; the Gate 4 guide names `IN_USE_PROTECTED` and `--quiet-hours`; the two review skills name `sandbox unavailable`; `dev-config` names `kiro-sol` and `model not offered`. The two instruction files that a reviewer reads say that a command that fails with `Operation not permitted` shows a limit of the sandbox and is not a finding.

### Fixed

- **The tasks dashboard and the quota dashboard no longer answer other web pages (`scripts/_local_request_guard.py`, `scripts/agy_quota.py`, `skills/check-tasks/resources/scripts/tasks_server.py`)**: both servers answered every page that the browser of the user had open, and some of their requests start programs. A request is now refused with 403 when its `Host` is not this machine, when its `Origin` is not the address that the request goes to, or when it asks `/api/` for another page without an `Origin`; the answers no longer carry `Access-Control-Allow-*` headers. No other page can show a dashboard in a frame, except the running tasks dashboard, which shows the quota dashboard; a browser panel of an IDE that uses a frame can therefore not open them. The tasks dashboard no longer asks the quota server for profile names, because its own server gives the same ones. Programs without these headers, such as `curl` or the kit itself, are answered as before. A dashboard page that is opened as a file can no longer send requests. The worktree path of a launch is one quoted word for the shell and for Terminal, and a path that is not absolute or starts with `~/`, or that holds a control character or a line separator, is refused with 400.
- **The task-observer references match what the tools do (`skills/task-observer/references/`)**: a resolved status is written with `d3nexus obs-close --status` and the entry is in `archive/` when the command returns; the references no longer describe a one-day wait or a hand-written resolved status. A fix that is only staged is recorded as `parked` with `parked_until: "staged batch skill-updates/<date> is installed"`, so it is not counted as delivered. Staging has one path, `skill-observations/skill-updates/<date>/`, the session-start step relays the `staged batch` lines of `d3nexus obs-check`, and a staged skill whose live directory changed after staging is installed file by file after a diff.
- **`manage_worker_pool.py <command> <epic>` finds an epic whose directory holds hyphens (`skills/dev-implementation/resources/scripts/manage_worker_pool.py`)**: the positional `<epic>` is kept as typed when an epic worktree, one of its slots or an epic folder of that name exists. Its hyphens became underscores in every case, so `triage-fix <epic>` looked for a slot path that did not exist.
- **`check_task_contract.py --tasks` runs without `--hld` (`skills/dev-implementation/resources/scripts/check_task_contract.py`)**: a backlog card of an epic that has no HLD is checked on its own. A note on stderr names the HLD checks that were skipped. The command stopped with `the following arguments are required: --hld`.
- **The suite list of `scripts/verify.sh` matches the test files on disk (`scripts/verify.sh`, `tests/test_g4t_verify_flags.py`)**: `skills/audit-account-block/resources/scripts/test_audit_account_block.py` is registered; no gate ran it. The entry of `test_validate_web_quality.py`, a file that never existed, is removed. Two tests fail when a tracked `test_*.py` is not registered or a registered suite is not on disk.
- **Five skills name their bundled files relative to the skill directory (`skills/check_secure_files`, `skills/copy_secure_configurations`, `skills/setup_variants`, `skills/setup_keybindings`, `skills/setup_local_keybindings`)**: the paths under `.agents/skills/<skill>/` failed when the skill came from the plugin. Section 5 of `scripts/verify.sh` fails when a `SKILL.md` names such a path.
- **A Claude quota check no longer probes other profiles' keychains (`scripts/agy_quota.py`)**: when the Claude credential in the host login keychain is missing or expired, `get_claude_oauth_token()` and `_read_claude_oauth_hints()` fall back only to the calling session's own profile keychain, and to nothing outside a profile home. They used to run `security find-generic-password` against every keychain under `antigravity_homes/`, so each keychain still locked after a reboot raised a macOS password dialog during `dev_config.py quota-check`, `run_external_review.py --auto-quota` and the quota dashboard, and another profile's credential could be copied into the host keychain.

- **A dispatch that answers nothing is `no_output` and exits `1` (epic `dispatch_truthfulness`; `scripts/_dispatch_answer.py`, `scripts/agy_dispatch.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`)**: a run that exited `0` with a blank stdout was reported as `ok`, so a worker that did nothing counted as done. The reason is `permission_denied` when either stream holds the refusal line of `agy`, else `empty_reply`, and the report quotes the stderr tail. The pool, the direct launch and the runner's own launch all apply the rule, for every CLI.
- **A refused `agy` reviewer is `permission_denied_plan_mode` and the next candidate runs (epic `dispatch_truthfulness`; `skills/dev-implementation/resources/scripts/run_external_review.py`)**: a reviewer that was refused a tool answered nothing, and the review was reported as a bad one. Every prompt that `run_external_review.py` sends to `agy` now starts with the shared read-only rule, the attempt gets its own kind, and under `--auto-quota` the run goes on as it does after a timeout; a single requested reviewer stops the run with the reason. Critic runs follow the same rule.
- **The runner asks the reviewer again and not the implementer (epic `dispatch_truthfulness`; `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`)**: each review pass began with an implementer run, so a `task-reviewer` that answered without a JSON object sent the implementer back to work and used a pass. The runner now dispatches the reviewer once more with the same prompt; a second reply without a JSON object stops the task with the reason, and the slot keeps its work.
- **A forced slot reset saves the work first (epic `dispatch_truthfulness`; `scripts/_slot_snapshot.py`, `skills/dev-implementation/resources/scripts/manage_worker_pool.py`, `scripts/resume_context.py`)**: the one command that a halted slot offered wiped its commits, changes and new files. A reset that would drop work now stores them as one commit under `refs/d3nexus/saved/<epic>/<task>/<time>` (files that git ignores are left out), prints `saved: <ref>` and `git merge --squash <ref>`, and both halt messages say so. The next brief of the task names the newest ref and warns that the work may not be right. When the work cannot be saved the reset stops with `SLOT_SAVE_FAILED`. A saved ref also holds untracked files, which can include secrets: never push these refs, and never use `git push --mirror` in such a repository.

- **An epic can no longer be merged and left "almost done" (`skills/dev-implementation/resources/scripts/_epic_closure.py`, `integrate_branch.py land`, `hooks/pre_tool_command_guard.py`, `skills/check-tasks`)**: four epics were merged with a plain `git merge`, which skips the Pre-Finish Hook, and the tasks dashboard showed them at 80 to 96% for days. `land` and the command guard now refuse a merge into `develop`, `main` or `master` that brings an epic with every task done but no HLD status `Done` and no row in `PROJECT_LEDGER.md`, and print the closing commands. When the epic must stay open, `--allow-open-epic <slug>` lets `land` through, and `D3NEXUS_ALLOW_OPEN_EPIC=1` in front of the command lets a plain `git merge` through. A new standalone design or plan that ships code without a ledger row gives a reminder and never a refusal. The dashboard labels an epic that is already in that state `Merged, not closed`.

- **A new package grounds its own files (epic `gate_parity_round2`; `skills/dev-implementation/resources/scripts/check_task_contract.py`)**: a task whose `Allowed files` lists a `(new)` manifest in a folder that does not exist yet, such as `crates/api/Cargo.toml`, and deeper `(new)` files of the same package, such as `crates/api/src/http/routes/users.rs`, had the deeper files refused for a missing directory. The manifest now grounds its folder and the files below it. A deep `(new)` file alone, or below an existing folder or the repository root, is still refused.

- **`check-quota --stop` stops the quota server and nothing else (epic `reviewer_isolation`; `scripts/agy_quota.py`)**: `get_server_pid` and `stop_server` ask for the listener of the port only, so a browser that shows the quota page is no longer ended with it. A process from the pid file counts only when it listens on the port or on one of the next nine, where the server moves when its port is taken, and its command line names `agy_quota`. A pid that the protection check refuses is left alone, SIGKILL follows SIGTERM only when the process still listens, and a host where `lsof` does not answer stops nothing and says so.
- **Cleanup no longer removes a worktree that somebody uses (epic `reviewer_isolation`; `skills/dev-implementation/resources/scripts/manage_worker_pool.py`, `scripts/worktree_gc.py`, `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py`, `skills/check-tasks/resources/scripts/tasks_server.py`)**: the pool cleanup, `worktree-gc`, the landing and the dashboard took a folder name that ends in a number or a clean tree as proof that the kit owned it, and a worktree, a program or a ledger row of somebody else was lost or at risk. Each of them now asks who uses the worktree last, before the removal.

### After updating

Each machine does four things once, because the old keychain password is in the public history of this repository and removing it from the files has no effect until it is changed: create `~/.d3nexus/keychain_pass` with the current keychain password and mode `600`; run `d3nexus keychain-rotate --apply` in a terminal, which changes the password of every profile keychain and replaces that file (when a keychain fails, the file stays as it was: run the command again at once with the same new password); create `~/.d3nexus/host_email` with the address of the host account and mode `600`; and, in a plugin clone whose dashboard page was modified by the old dashboard, run `git restore -- skills/check-quota/resources/dashboard/quota_dashboard.html` before the update so it applies without a conflict. Stop both dashboards before these steps, change every launcher of your own that holds the old password so that it reads the file, and update or unset `AGY_KEYCHAIN_PASS`, which takes precedence over the file.

A dispatch that ends without an answer now exits `1` as `no_output`; it exited `0` as `ok` before, so a script that took exit `0` for finished work will see failures that were hidden. A task whose `Allowed files` list has a gap now shows at dispatch as `scope_violation`: the report names the path and nothing is reverted, so amend the list instead of running the worker again. A plugin clone keeps the old behaviour until it is updated, and an older `dispatch` and a newer one use the same lock file, so they exclude each other.

After the update of `gate_parity_round2`, five things behave differently in every project. The gate before the review takes the time of the full profile, because it runs the `epic` profile: at the median it adds at most four minutes, and an epic whose review changes code pays for two full gates. A base that is red today stops the next epic at Gate 2 or before Wave 1 (`BASE_GATE: RED`) until a task owns the check with a `Base gate owner: <provider>:<capability> -> task_NN` line in the HLD, or the base is repaired; `d3nexus base-gate run --force` runs the checks again for a result that came from a flaky check. A receipt of the `pr` profile no longer admits a review: a project that ran `--profile pr` before the review runs `d3nexus quality-check --profile epic --execute --base-ref <base>`, then `d3nexus prove-tests --epic-dir <name> --base <base>`, and then `d3nexus quality-check --mark-pre-review-complete --base-ref <base>`. After a review without code changes, `--finalize-pre-review --epic-dir <name>` completes the receipt, and a rebind does not. Epics that are past Gate 2 are not asked for `--repeat-each` on their Playwright specs.

After the update of `reviewer_isolation`, four things behave differently in every project. A Kiro or Claude review that is started inside a sandbox, for example from an agent that runs under `sandbox-exec` itself, is skipped with `sandbox unavailable: <cause>` and the next provider is asked; no option turns this off, and Codex and Antigravity are not affected. `archive-done` stops with exit `1` when several epics are finished and the branch does not name one: pass `--epic-dir <name>` or `--all`. `worktree-gc` keeps a worktree for 6 hours after its last commit, and `--quiet-hours 0` turns that off for one run. A landing no longer refuses because the main checkout holds uncommitted ledger rows of other epics, when only ledger files collide, nothing is staged and the change only adds rows; otherwise it refuses with exit `3` as before. A landing that could not put the rows back says so, and `integrate_branch.py restore-ledgers --base <base>` does it. To review with Kiro on `gpt-5.6-sol`, bind the persona to `kiro-sol` with `/d3nexus:dev-config`; the shipped presets are unchanged.

Stop a running tasks dashboard and quota dashboard before the update and open them again after it: a server that was started before the update still answers every web page. The buttons of a dashboard page that is opened as a file no longer work, which includes the quota page that `/check-quota` shows in the chat; open `check-quota --ui` instead.

### Known limitations

- **`observation_closure_loop`**
  - Work without an HLD, such as a fix branch or a standalone plan, has no close step. Close its observations with `d3nexus obs-close`.
- **`account_exposure_hardening`**
  - The git history was not rewritten, so the old password and addresses stay readable in it.
  - Names of host profile folders are still in tracked files. `check-exposure` counts them as a warning and does not fail.
  - The exposure check knows four spellings of a password in a file. It does not find other forms.
  - The new password is visible in the process list while the `security` tool runs.
- **`dispatch_truthfulness`**
  - An `agy` worker with write access still runs without the permission checks of `agy`. A changed file outside the list is reported after the run and not prevented, and a write outside the checkout is not seen.
  - The rule that a blank answer is a failure was not yet tried with a live read-only dispatch of Codex and Antigravity.
  - Nothing deletes the saved refs under `refs/d3nexus/saved/`.
- **`gate_parity_round2`**
  - An epic whose review changes code pays for two full gates.
  - The result for the base is kept for seven days, so a check that depends on the date or the host can still fail at the final gate.
  - The rule on repeated browser tests reads the command as text. It does not prove that Playwright ran.
- **`reviewer_isolation`**
  - The sandbox covers reviews by Kiro and Claude and read-only dispatches of Kiro. A read-only dispatch of Claude has only the plan mode of Claude itself. Codex, Antigravity and every agent that writes code run without it.
  - The sandbox needs macOS. On another system, reviews by Kiro and Claude are skipped; use Codex or Antigravity there.
  - A sandboxed reviewer can still read ordinary folders outside the copy, use the internet and read the clipboard, and the provider receives the source code. Claude can still reach the login keychain, because it logs in through it.
  - Secret files are found by name. A secret that a build copied into its output is not found.
  - A reviewer in the sandbox cannot run tests that need a server on the same machine.
  - The usage check does not see open files of other users, or a program that starts between the last question and the removal.
- **Local dashboards**
  - A local program that sends no browser headers is still answered. It runs with the rights of the user already.
- **From `1.47.0`**
  - The limitations listed there stay, except those that this release solved: the hard-coded keychain password and host account details, orphan workers, lost work after a forced reset, the unused `permission_denied_plan_mode`, the lost `parked_until`, the missing design warnings, and the need for `--hld`.

---

## 1.47.0 — 2026-12-23

Publishes nine epics that were merged between 2026-12-17 and 2026-12-23, and the fixes made between them. Versions `1.46.1` and `1.46.2` were committed and tagged on the maintainer's machine only; they reach the remote for the first time with this release. If you update from `1.46.0`, the `1.46.1` and `1.46.2` entries below are also new to you: `1.46.1` adds a `PreToolUse` command guard that refuses or reroutes test commands, and the macOS OOM guard. Read **Upgrade notes** before updating a project: several checks now block where they used to pass, and headless `agy` write-mode workers now run without agy permission checks.

What each epic changes:

- **`kit_foundation_hygiene_and_memory`**: Charter scaffolding now covers native Android and iOS, observation-log commands follow `D3NEXUS_OBS_DIR` and fail on a missing path, and `resume_context.py` keeps the next step, pending decisions and the main checkout intact.
- **`external_review_isolation_and_failover`**: External reviews now run in a detached worktree pinned to the reviewed commit, skip expired logins instead of stopping, check reviewer availability before the test suites run, and can restart rounds with `--new-revision`.
- **`account_safety_doc_linter_and_shared_contracts`**: Fixes the account audit, document linter, shared-contract sync, impact analysis, quota daemon and Visual Companion server; `sync_contracts.py ack` now refuses uncommitted Hub contracts, and `check` reports pending RFCs separately from drift.
- **`quality_gate_cache_coverage_and_host_load`**: The quality gate checks build outputs before reusing a cached `PASS`, resolves the base branch instead of assuming `main`, reports host problems as `BLOCKED`, and stops passing diff coverage that measured no lines.
- **`dispatch_supervision_pool_and_full_auto_safety`**: Dispatches end the whole worker tree when stopped, the worker pool refuses to reset a slot that holds work, and Full Auto `log-decision` requires a valid `stage`.
- **`tasks_dashboard_parallel_telemetry_and_timing`**: The `check-tasks` dashboard shows parallel quality checks, finds reviews written in side worktrees, marks completed standalone plans `done` and starts an epic's clock at its Stage 1 spec; `estimate_heartbeat.py` accepts `scheduled`.
- **`quality_providers_bootstrap_and_stage4_integration`**: Stage 4 can merge the base into a branch without rewriting commit SHAs, validators reject symlinked build-directory mounts and gain a mobile `--preflight`, and the Rust warm base evicts old Cargo profiles.
- **`readiness_packaging_and_contract_parser_hardening`**: Design-time validators reject fewer valid task files and catch more design mistakes before a worker starts; packaging a queued epic now passes readiness, and Gate 1 refuses filler replies.
- **`tierc_provenance_done_gate_and_shift_left_replay`**: Design-time checks now catch task contracts that used to fail only at a Stage 3 done gate, a Stage 3 revision keeps the epic's state, and the Pre-Review Gate and `finalize-slot` run more checks.

Fixes outside the epics: stops the macOS OOM guard from killing build and test workers when the disk is low but RAM is plentiful, and makes the quality gate and `d3nexus safe-run` use the same limits. Also gives every session a locked way to create an observation file, and stops the shared observation log from failing the static checks of an unrelated change.

### Added

- **`d3nexus obs-next-id` issues the next observation id under a lock (epic `kit_foundation_hygiene_and_memory`; `scripts/observation_log_tools.py`, `bin/d3nexus`)**: it takes an exclusive `flock` on `observation-log/.obs.lock`, prints the next id and advances `archive/.id-floor`. `d3nexus obs-close` takes the same lock. Before, ids came from an unlocked shell snippet. A missing log directory is exit `2`.
- **`--no-sync-title` and `D3NEXUS_NO_SYNC_TITLE` stop `.vscode/settings.json` writes (epic `kit_foundation_hygiene_and_memory`; `scripts/resume_context.py`)**: `--state`, `--checkpoint`, `--complete`, `--compact` and the default output each rewrite `window.title` and the bar colours. With the flag, or the variable set to `1`, `true` or `yes`, none of them does. Suppression wins over `--sync-title`.
- **`d3nexus charter init` detects standalone Android and iOS projects (epic `kit_foundation_hygiene_and_memory`; `scripts/project_charter.py`)**: before, only Flutter-nested paths were candidates. New candidates include `build.gradle*`, `buildSrc/**`, `konsist-test/**`, `Project.swift`, `Tuist/**`, `Package.swift`, `ArchTests/**` and `**/*.entitlements`, plus `PROJECT_RULES.md` and `.agents/rules/**` as behaviour documents. A glob is still written only when it matches a file.
- **`run --new-revision` starts a fresh Round 1 after a redesign (epic `external_review_isolation_and_failover`; `run_external_review.py`, `lifecycle_runner.py`, `critic_review.py`, `check_tasks.py`)**: the active rounds move into a `## Superseded Rounds` section at the top of the review file, and the readers of review files count only active rounds. `record-decision --expected-round-sha` and `--expected-revision` refuse, with exit `2`, a decision aimed at a round that was replaced.
- **`--startup-idle-timeout`, and saved ad-hoc output (epic `external_review_isolation_and_failover`; `run_external_review.py`)**: a reviewer that writes nothing is stopped after `180` seconds (`0` disables); before, only `--idle-timeout` (`900`) caught it. Ad-hoc and `--doc` reviews now write `build/reviews/*_adhoc_*.raw.log` and `.md`; before, they kept nothing. `--developer-note` now reaches all five review modes.
- **Impact analysis covers Rust, Astro and TSX/JSX (epic `account_safety_doc_linter_and_shared_contracts`; `check_code_impact.py`)**: the caller scan now reads `.rs`, `.astro`, `.tsx`, `.jsx`, `.mjs` and `.cjs`. Test pairing now works across extensions, for inline Rust `#[cfg(test)]` modules and for 2- and 3-character stems. New fields: `coverage_state` (no test and no report is now `NO_PAIRED_TEST_NO_REPORT`; before it looked like a measured `0.0%`), `contract_gate_tests` and `manifest_parity_tests`.
- **`required_outputs` in a `capability_cache` entry (epic `quality_gate_cache_coverage_and_host_load`; `_capability_cache.py`, the six `*-quality.schema.json`)**: before, a cache hit in a fresh worktree reused a `PASS` although the capability's build output was not on disk. Now a listed file or non-empty directory must exist, or lookup misses with `required_output_missing` and the capability runs. Globs and `..` are rejected with `invalid_capability_cache`. The key is optional.
- **`--plan`, `--no-cache`, `--host-memory-gate {0,2,4}` and `--host-load-max` (epic `quality_gate_cache_coverage_and_host_load`; `verify_polyglot_registry.py`)**: `--plan` lists the ordered capabilities with their cache status (`would_hit`, `miss:<reason>`, `key_commands_unprobed`, `uncached`), runs no command and writes no `gate4_receipt.json`. `--no-cache` skips the cache lookup and still stores a clean `PASS`. The two host flags apply to the outer run only.
- **Top-level `base_ref` in `check_quality.json` and a resolved default base (epic `quality_gate_cache_coverage_and_host_load`; `verify_polyglot_registry.py`, `check-quality.schema.json`)**: before, a run without `--base-ref` used `main`. Now the base comes from `--base-ref`, the registry `base_ref`, `.agents/contract_map.json`, `origin/HEAD`, then the local `develop` or `main`. With none, the run is `BLOCKED` (`unresolved_base_ref`) before any capability starts.
- **Disk floor and queue figures for dispatches (epic `dispatch_supervision_pool_and_full_auto_safety`; `scripts/dev_config.py`, `scripts/agy_dispatch.py`, `scripts/token_report.py`)**: `dev_config.py dispatch` and `dispatch-wave` accept `--min-free-disk <GiB>` (or `D3NEXUS_DISPATCH_MIN_FREE_DISK_GB`; off when unset or `0`). Free space at `--cwd` is checked before the start and every `2` s. Below the floor the worker tree is ended with `status="low_disk"`, exit `1`. Dispatch ledger rows hold `queued_seconds` and `exec_intervals`, and `token_report.py` adds `dispatch_concurrency`.
- **`manage_worker_pool.py sweep-observations` (epic `dispatch_supervision_pool_and_full_auto_safety`; `manage_worker_pool.py`, `audit_epic.py`)**: `--list` shows the task review observations; `--record <note_id> --disposition FIX_NOW|DEFER|DISMISS --rationale "<text>" [--ref <ref>]` writes `review_observation_dispositions.jsonl`. `FIX_NOW` needs `--ref`, and `DEFER` is refused for an observation about a fail-open check (exit `1`). `audit_epic.py` prints `### Task review observations` and adds `unswept-task-observations` to the `HUMAN_READ_REQUIRED` reasons.
- **The live quality banner shows parallel checks (epic `tasks_dashboard_parallel_telemetry_and_timing`; `verify_polyglot_registry.py`, `tasks_dashboard.html`)**: before, a run entry in `quality_active.json` held one cursor, so the banner showed one check of several in flight. Now each entry also holds `worktree`, `total_checks`, `completed_checks`, `cached_checks`, `failed_checks` and `running_checks`. The banner shows `completed/total`, one row per running check with its elapsed seconds, `N cached` and `N failed` badges, and the worktree name. An entry without the new fields is drawn as before.
- **`scripts/estimate_heartbeat.py --quality-profile scheduled` (epic `tasks_dashboard_parallel_telemetry_and_timing`; `scripts/estimate_heartbeat.py`, `verify_polyglot_registry.py`)**: before, `scheduled` was not an accepted choice. Now it has the `245` second baseline of `release`, and a `--profile scheduled` quality run has a lease TTL of `500` seconds without E2E.
- **`rebase --strategy merge` keeps commit SHAs (epic `quality_providers_bootstrap_and_stage4_integration`; `integrate_branch.py`)**: before, integrating the base always rebased, which broke the SHAs recorded in `.devtool/GATE_LEDGER.md` and `handoff.md`. Now `--strategy merge` merges the base with `--no-ff`, exits `2` on conflicts, supports `--continue` and `--abort`, and accepts a pushed branch. `preflight` returns `sha_pinned_refs`. `verify-tier` returns `changed_test_files`.
- **Mobile `--preflight` and a Flutter FFI bindings step (epic `quality_providers_bootstrap_and_stage4_integration`; `validate_{android,ios,flutter}_quality.py`, `bootstrap_worktree.sh`)**: `--preflight` deletes `*.profraw` files older than `30` seconds and reports `low_disk_space` below `12` GiB free. Any finding gives `BLOCKED` and exit `1`. Worktree bootstrap runs `scripts/ensure_bindings_flutter.sh` when the project has it, and stops if it fails.
- **`check-conflicts` reports overlaps outside the active board (epic `quality_providers_bootstrap_and_stage4_integration`; `sync_task_status.py`)**: when no active task conflicts, it prints `note:` lines for paths named in `docs/superpowers/plans/*.md` and `.devtool/state/`, for sibling epics still in `backlog` and for ordering notes in sibling HLDs, and `warning:` for a shared UI surface. The exit code is still `1` only for an active conflict. `--json` prints the whole analysis.
- **`dev_config.py dispatch --print-env` (epic `readiness_packaging_and_contract_parser_hardening`; `scripts/dev_config.py`)**: prints the environment a dispatched worker would start with and exits. `--env-format` is `json` (default) or `shell`. `dispatch --role` and `dispatch-wave --role` now declare the choices `orchestrator` and `runner`.
- **New `--design` checks (epic `readiness_packaging_and_contract_parser_hardening`; `check_task_contract.py`, `task_contract.py`)**: these now fail: an option that a kit script's `argparse` parser does not define, in Verification rows or `## Decisions Already Made`; `check_bdd_traceability.py tests` without `--scenarios` and `--roots`; a `cargo test` `RED` row that expects `exit 1` (use `exit 101`, or `exit 100` for `cargo nextest run`); with `--hld`, a `TIER-C` file that no `Integration results` command names. New warnings: a missing or shared root lockfile, a missing sibling manifest, and unlisted test callers of a symbol whose return shape changes.
- **Three R6 readiness checks (epic `readiness_packaging_and_contract_parser_hardening`; `check_epic_readiness.py`)**: `FAIL` for an empty scenario or task cell in the HLD `## Spec Requirements` table, and for a row that uses a path a non-ancestor task marks `(new)` (`wave-order inversion`). `WARN` for a `REQ-<n>` or `AC-<n>` id that no task mentions, and for a row that expects stdout from a script its task describes as silent.
- **`package_epic.py --check-only` and `--strict-replay-proof` (epic `tierc_provenance_done_gate_and_shift_left_replay`; `package_epic.py`)**: `--check-only` runs the Spec Errata, readiness and replay-proof checks, writes nothing, and exits `1` on failure. Packaging now warns when `replay_proof.json` is stale against `HEAD`; with `--strict-replay-proof` a stale or missing proof exits `1`.
- **Replay runs `Run:` blocks and writes a proof (epic `tierc_provenance_done_gate_and_shift_left_replay`; `replay_task_text.py`, `check_epic_readiness.py`)**: a `Run:` or `Run after edits:` line followed by a fenced `bash`, `sh` or `shell` block runs during replay and fails if it writes outside `Allowed files`. `--replay-worktree <path>` replays in an existing worktree at `HEAD`. A missing executable or unset `Needs:` variable is `R8 SKIP (environment)`; before, `R8 FAIL`. Epic replay writes `replay_proof.json` in the epic folder.
- **`(derived)` evidence files and measurement-only tasks (epic `tierc_provenance_done_gate_and_shift_left_replay`; `task_contract.py`, `run_task_checks.py`)**: an `Evidence files:` bullet ending in `(derived)` is bound to the `verify` run's digest, not the `measure` run's. A task with no code change passes done-gate Condition 4 when its `measure` run passed and its evidence files are not empty; before, it failed.
- **Contract-map, lockstep and security checks before a merge (epic `tierc_provenance_done_gate_and_shift_left_replay`; `resolve_task_quality_plan.py`, `check_epic_readiness.py`, `manage_worker_pool.py`)**: the quality plan prints `CONTRACT-MAP:`, `PR-IMPACT:` and `TIER-B [audits/security]:` lines. Readiness R1 fails on an uncovered contract-map domain or a missing lockstep counterpart. `finalize-slot` runs the manifest `security` capability on the slot's changed files and returns `MECHANICAL_GATE_FAILED` on a non-zero exit.
- **`run --strict-cross-family` keeps the fail-closed rule for load-bearing epics (`run_external_review.py`)**: with the flag, a run under `--auto-quota` exits `3` (`EXIT_CANDIDATES_EXHAUSTED`) when every cross-family reviewer is spent, and calls no same-family provider. Nothing in the kit passes the flag.
- **`d3nexus obs-new --slug <slug>` creates an observation file under the id lock (`scripts/observation_log_tools.py`, `bin/d3nexus`)**:
  - While it holds `.obs.lock`, it issues the next id, advances `archive/.id-floor` and creates `NNNN-<slug>.md` with a schema-valid header, then prints the path. It never overwrites an existing path; if the name is taken, it moves to the next id.
  - A slug that would fail `check` is refused with exit `2` before any id is issued.
  - The file is written whole and then linked to its name, so a run that fails midway leaves no empty file for `check` to reject.
  - `d3nexus obs-next-id` is unchanged.
- **`d3nexus obs-check` is the strict schema check of the observation log (`scripts/observation_log_tools.py`, `bin/d3nexus`)**: it reads the session's pinned log from any project, exits `1` on a bad filename or header, and exits `2` when the log is missing. The weekly review now runs it in Step 1 (`skills/task-observer/references/weekly-review.md`).

### Changed

- **Observation-log commands follow `D3NEXUS_OBS_DIR` first and fail on a missing path (epic `kit_foundation_hygiene_and_memory`; `scripts/observation_log_tools.py`)**: `obs-search`, `obs-close`, `obs-next-id` and `resume_context.py --close-obs` now resolve `--log-dir`, then `D3NEXUS_OBS_LOG`, then `$D3NEXUS_OBS_DIR/observation-log`, then the repository's own log. Before, a repo-local log won over `D3NEXUS_OBS_DIR`. A wrong `D3NEXUS_OBS_DIR` is exit `2`, without fallback. `check` with a missing `--log-dir` or `D3NEXUS_OBS_LOG` path exits `2`; before, it skipped with exit `0`.
- **`--state` reports a cleared pending decision, and Gates 1 and 2 stay in a linked worktree (epic `kit_foundation_hygiene_and_memory`; `scripts/resume_context.py`)**: before, the decision was cleared silently, and `stopped` or `quota` did not count as paused. Now a status with the whole word `stop`, `stopped` or `quota` keeps it, a cleared one adds `(cleared pending decision; pass --keep-pending to retain)` to the output line, and `--keep-pending` always keeps it. `--gate` and `--revoke-gate` for Gate 1 or 2 from a linked worktree now write that worktree's `.devtool/GATE_LEDGER.md`; before, they changed the main checkout's tracked ledger.
- **Reviewers run in a detached worktree pinned to the reviewed commit (epic `external_review_isolation_and_failover`; `run_external_review.py`, `proof_workspace.py`)**: before, a commit on the source checkout during a review discarded the round as `tree modified`. Now the reviewer runs in `.worktrees/<target>-review-<pid>` at `HEAD`, and the base ref is resolved to a commit id at the start. Only one `run` per `<epic_dir>:<kind>` is allowed. `SIGTERM`, `SIGHUP` and Ctrl-C kill the reviewer's process group and remove the worktree. Under `--auto-quota`, a reviewer that changes its worktree or times out is skipped and the next candidate runs.
- **Reviewer availability is checked before the pre-checks (epic `external_review_isolation_and_failover`; `run_external_review.py`)**: before, the epic's test suites ran for minutes and only then no reviewer had quota. Now a read-only preflight exits `3` first, and each `quota:` skip line ends with `resets=<time> (<countdown>)` when known. The database and port variables passed to the pre-checks are printed, with secrets shown as `<set>`.
- **The document linter follows CommonMark fences and gains two checks (epic `account_safety_doc_linter_and_shared_contracts`; `check_document.py`)**: before, headings inside `~~~` or four-backtick fences, or fences in a list item, were counted as sections; any `### Task ...` heading needed a ToC entry; `file:///` links were reported as broken. Now only `### Task <number>` needs an entry and `file://` links resolve. New: `--check-tracked-links` fails a link to a file git does not track, and a `stateDiagram-v2` transition label with `;`, `--` or `->` is a finding.
- **`ack` refuses uncommitted Hub contracts; `check` separates pending RFCs from drift (epic `account_safety_doc_linter_and_shared_contracts`; `sync_contracts.py`)**: before, `ack` recorded the Hub `HEAD` SHA for files with uncommitted edits. Now it exits `1` with `UNCOMMITTED_HUB_CONTRACTS` unless `--allow-uncommitted-hub` is passed, and `check` and `diff-check` warn `UNREPRODUCIBLE_HUB_PROOF` when the recorded commit does not reproduce the acknowledged hashes. Unacknowledged RFCs over unchanged files are `PENDING_RFCS`, not `DRIFT_DETECTED`. `ack --fail-on-pinned-tests` exits `1` when a test pins the replaced watermark with `confidence=high`. A symlink to the Hub's `shared-contracts` container now resolves; the code scan uses `git ls-files`.
- **Host pressure is `BLOCKED` with a named cause (epic `quality_gate_cache_coverage_and_host_load`; `_host_heavy_semaphore.py`, `verify_polyglot_registry.py`, `scripts/verify.sh`)**: a capability ended by `SIGKILL` that matches the OOM guard's audit log is `BLOCKED` (`host_low_swap_disk` or `host_oom_guard_kill`), and one that exits `75` is `BLOCKED` (`host_busy`). Before, both were `FAIL`. A memory-pressure `host_busy` lists the five largest processes (`[top RSS: ...]`). `D3NEXUS_HOST_*` gate variables no longer reach capability commands. `host_tuning.py bench` holds a heavy slot. New `scripts/verify.sh --host-load-gate` exits `75` when the load stays high.
- **Reports show cache hits and failing checks (epic `quality_gate_cache_coverage_and_host_load`; `aggregate_quality_results.py`, `verify_polyglot_registry.py`)**: the executive report has a `## Check Details` table and a `cache_hit` count, and a `FAIL` names its failing check ids. `--compact` output adds `(cache_hit: <short_sha>)`, and after a failure `BRANCH_HISTORY_HINT:` or `FAILURE_ATTRIBUTION_RULE:`. Validator output that is not `PASS` ends with `[kit=d3nexus@<version>, schema=<path>]`.
- **`d3nexus full-auto log-decision` requires `stage` and caps `FIX_LOOP` pivots (epic `dispatch_supervision_pool_and_full_auto_safety`; `scripts/full_auto_mode.py`)**: before, a missing `stage` was stored as `cross_model_review`. Now it must be `stage_1`, `design_critic`, `gate_1`, `stage_2`, `principal_review`, `gate_2`, `gate_3`, `implementation`, `task_review`, `cross_model_review` or `gate4` (JSON or the new `--stage` flag); otherwise exit `2`. A second `FIX_LOOP` decision for one `pivot_key` exits `2` with `PIVOT_EXHAUSTED_FIX_LOOP` and writes nothing.
- **The worker pool keeps a slot that holds unfinished work (epic `dispatch_supervision_pool_and_full_auto_safety`; `manage_worker_pool.py`, `lifecycle_runner.py`)**: `sync` and `init` stop with `SLOT_PRESERVED_FAILED` (exit `1`) when a slot has uncommitted or unmerged work and is `failed`, was left active by a runner, or has no readable heartbeat entry. `sync` accepts `--status failed` and `--force-reset`; the runner marks failed slots `failed`. `finalize-slot --resume-merge` finishes a finalize that crashed before or after the merge. An `--epic-slug` that disagrees with the task metadata or the `epic/<slug>` branch gives `EPIC_SLUG_MISMATCH`.
- **`agy` dispatch and role briefs (epic `dispatch_supervision_pool_and_full_auto_safety`; `scripts/agy_dispatch.py`, `scripts/resume_context.py`)**: pooled dispatch and `quota-check` use only profiles that offer the persona's model; if none does, the result is `reason="model_not_offered"`, exit `1`. With an empty pool, dispatches wait for `agy-direct-<host>.lock` (`--wait`, or `1800` s when `0`), then fail with `status="slot_busy"`. An `agy` `task-reviewer` brief asks for file reading only and gets the slot diff under `REVIEW DELTA`. A `fix-planner` brief requires `## Same-Family Enumeration`, `## Before/After Trace` and `## Convergence Options`.
- **Epics are listed and timed from Stage 1 (epic `tasks_dashboard_parallel_telemetry_and_timing`; `check_tasks.py`, `tasks_dashboard.html`, `skills/dev-brainstorming/SKILL.md`)**: the epic list now includes each `docs/superpowers/specs/*-design.md` and each live `.devtool/state/<slug>.md` that no epic folder, plan or ledger milestone covers, as `source_kind: "spec"`: `in_progress` when a state file or an event beyond Stage 0 exists, otherwise `unstarted`. `started_at` ignores events that begin with `Stage 0` or `Ready for Stage 1`, and uses the spec's first-add date from `git log --follow --diff-filter=A`. Before, a spec moved into `.devtool/epic/<slug>/` made the epic appear to start on the day of the move.
- **A standalone plan with every task complete is `done` (epic `tasks_dashboard_parallel_telemetry_and_timing`; `check_tasks.py`)**: before, it stayed `in_progress` until its completion was recorded. Now it is `done` when every task has a `Task <N>: complete` line in `.superpowers/sdd/<plan-stem>/progress.md`, or when no worktree is active and every task section has checkboxes with none unchecked. Its tasks leave the active list. The ledger of a `<stem>.en.md` plan is now also read from `.superpowers/sdd/<stem>.en/`.
- **The review viewer opens the latest round that has a verdict (epic `tasks_dashboard_parallel_telemetry_and_timing`; `tasks_server.py`)**: before, a request without a round opened the lowest round. Now it opens the highest round whose verdict is not empty or a placeholder such as `PENDING`, `UNKNOWN` or `TBD`; with no verdict at all, the highest round.
- **Symlinked pool mounts on build directories are rejected (epic `quality_providers_bootstrap_and_stage4_integration`; `_provider_manifest_common.py`, `scaffold_quality_manifest.py`)**: before, `pool_mounts` accepted `"mode": "symlink"` on any path. Now a path with a segment `.gradle`, `.build`, `build`, `.dart_tool` or `target` gives `forbidden_symlink_pool_mount` (`BLOCKED`); use `cow_copy`. Mobile validators reject `docs` and `.devtool` in `capability_cache.test.closure` (`non_hermetic_test_closure`).
- **The Rust warm base evicts old profiles and re-warms by age and size (epic `quality_providers_bootstrap_and_stage4_integration`; `scripts/_worktree_storage.py`)**: before, the sweep cleaned only `target/debug`, and a stamp matching `HEAD` was always fresh. Now each warm deletes other Cargo profile directories idle for `14` days. A base is warmed again after `D3NEXUS_WARM_MAX_AGE_DAYS` (default `7`) or above `D3NEXUS_WARM_TARGET_MAX_GB` (default `25`). A skipped sweep prints `WARM_SWEEP_WARNING=<detail>` at bootstrap.
- **Readiness R1 and `--baseline` (epic `readiness_packaging_and_contract_parser_hardening`; `check_epic_readiness.py`)**: R1 runs `check_document.py --check-tracked-links` on the epic documents, so a link to an untracked, unstaged file fails. `--baseline` now runs when only `.devtool/` is dirty; before, any dirty file skipped it. Its rows use the worker environment, and rows that match a `(new)` glob are skipped.
- **Queued packaging and Gate 1 (epic `readiness_packaging_and_contract_parser_hardening`; `package_epic.py`, `scripts/resume_context.py`)**: an HLD Status that starts with `Queued` becomes `Packaged (<date>) — queued`; before, R7 failed right after packaging. While a task is `backlog`, `handoff.md` and `--emit-prompt implement` say to run `sync_task_status.py promote` first. If R7 fails after the write, both files are restored. Gate 1 returns `AMBIGUOUS_GATE1_CONFIRMATION` for a reply made only of filler words, such as `okay, continue`.
- **The Pre-Review Gate runs fast static `epic`-only capabilities (epic `tierc_provenance_done_gate_and_shift_left_replay`; `verify_polyglot_registry.py`)**: `--profile pr` now also runs the `epic` capabilities named in the manifest's new `run_before_review` list or in a built-in list, except those in `heavy_capabilities`. Python providers add a `downstream_tests` step for pytest files covering the changed modules. Before, `pr` ran only its own list.
  - Built-in list: `format`, `type_check`, `ui_audit`, `style_audit`, `divergence`, `license`, `anti_stub`, `boundaries`, `security`, `pr_diff_audit`, `contract_diff`.
- **Design checks follow the done gate on Tier C, devices and test scope (epic `tierc_provenance_done_gate_and_shift_left_replay`; `check_task_contract.py`, `run_task_checks.py`, `manage_worker_pool.py`)**: `--design` applies the done gate's integration-provenance rule to `TIER-C` test paths. A device-bound command is checked in `RED`, `GREEN`, `REGRESSION` and `TIER-C` rows and needs a recognised `Needs:` token; before, any `Needs:` value exempted it. `SCOPE` no longer asks for `(amend)` on a test that a `done` task of the same epic created. `verify` records `rerun_after_failure: true` when it passes after a failed run. `finalize-slot` accepts a `[Tier A - Unit]` scenario proven by a passing `TIER-C` results report.
  - Recognised tokens: `FLUTTER_DEVICE`, `ANDROID_DEVICE`, `ANDROID_EMULATOR`, `IOS_SIMULATOR`, `PLAYWRIGHT_BROWSER`, `DOCKER_LIVE`, `RUST_LIVE_ENV`, or the stack's `default_needs_hint`.
- **Cross-family exhaustion on a load-bearing epic is a warning, not exit `3` (`run_external_review.py`)**: before, `run --auto-quota` stopped with exit `3` even when a same-family reviewer was ready. Now it prints `warning: all cross-family review candidates exhausted on load-bearing epic; falling back to same-family provider` on `stderr`, tries the same-family candidates and records the round with `- **Family**: <family> (same-family fallback)`. Exit `3` still means that every eligible candidate is spent.
- **agy headless argv changed in both modes (`scripts/persona_config.py`)**: write mode is now `agy --model <id> --mode auto --dangerously-skip-permissions`. Before, a worker in a slot was denied `read_file` on rules and skills outside the slot. Read-only mode is now `agy --sandbox --mode plan --model <id> --settings <json>`, where the JSON (`AGY_READ_ONLY_PLAN_SETTINGS_JSON`) allows `command(*)`, `read_file(*)`, `list_dir(*)`, `grep_search(*)` and `find_by_name(*)`. Before, a plan-mode reviewer could have a tool call denied and return empty output.
- **agy task-reviewer briefs forbid shell commands, and an empty reply is named (`lifecycle_runner.py`)**: when `ai_architect_reviewer` resolves to agy, the Pass 1 and Pass 2 briefs carry a `HARD PROHIBITION` line against shell tools. A reply with no JSON summary and `jetski: no output produced` is now reported as `permission_denied_plan_mode`. Before, it read `verdict=UNPARSEABLE`.
- **Section 10b of `scripts/verify.sh` reports observation-log schema errors as warnings**:
  - The log is outside git and every session of every project writes to it, so a malformed file left by another session failed the static checks of whatever change was being verified. Section 10b now runs `observation_log_tools.py check --warn-only`: each error is printed as `WARN` and the section passes. A log path set through `--log-dir` or `D3NEXUS_OBS_LOG` that does not exist still fails with exit `2`.
  - `observation_log_tools.py check` without the flag is unchanged and still exits `1`.
  - A file that is not valid UTF-8 is now reported as an `unreadable file` schema error. Before, it stopped `check` with a traceback.
- **`scripts/verify.sh --quiet` prints the `WARN` lines of a section that passed**: before, the output of a passing section was dropped, so a duplicate-id warning never reached the reader. At most `25` lines are printed for a section, followed by a count of the rest.
- **Skill guidance from the task-observer review of `1.46.0` (63 files under `skills/`, one under `docs/architecture/`)**: `dev-brainstorming` and `dev-designer` gain a grounding reference each (`skills/dev-brainstorming/references/grounding-and-self-review.md`, `skills/dev-designer/references/design-grounding-checklists.md`), read on demand. The same change edits 36 `SKILL.md` files and 27 reference files to remove contradictions between the Stage 2 and Stage 3 instructions, and trims `skills/dev-implementation/SKILL.md` under its word cap. No script, flag or exit code changes.

### Fixed

- **`--compact` and `--complete` keep state intact, and tests no longer write to the calling repository's git config (epic `kit_foundation_hygiene_and_memory`; `scripts/resume_context.py`, `tests/conftest.py`)**: `--compact` now lists `Next Immediate Step` and `Repo/Task Status` before decisions and ends with `... (truncated <N> lines; see .devtool/state/<epic>.md)`; before, the next step could be cut. `--complete` replaces a wrapped `Status:` item whole, and removes force-added ignored files under `.devtool/state/` and `.devtool/logs/` from the index of the active tree. A pytest session fixture strips `GIT_DIR`, `GIT_WORK_TREE` and six related variables.
- **An expired Claude or Codex login is `NEED_LOGIN`, not cached `ACTIVE` (epic `external_review_isolation_and_failover`; `scripts/agy_quota.py`, `scripts/persona_config.py`, `run_external_review.py`)**: HTTP `401` or `403` from the usage endpoint now returns `status: NEED_LOGIN`. OAuth-expiry lines and `AGY_ERROR:` banners count as a provider failure, so `--auto-quota` moves to the next candidate. `claude` and `codex` launched by the kit from an isolated profile get the host `HOME` when a login exists there; `agy` keeps its profile `HOME`.
- **False clean passes and false dirty trees (epic `external_review_isolation_and_failover`; `run_external_review.py`, `scripts/_bookkeeping_paths.py`, `verify_polyglot_registry.py`)**: a Principal Review whose `--base` equals `HEAD` now derives the pre-epic base instead of reviewing an empty diff, and a `PASS` that disclaims its own scope is rejected. Findings written without brackets (`Important <file>:<loc> — ...`) are parsed. Rows appended to `.devtool/GATE_LEDGER.md` no longer block a review or the quality gate, and a dirty tree now lists its blocking paths.
- **The account audit keeps `.pb` conversations and kills only Antigravity processes (epic `account_safety_doc_linter_and_shared_contracts`; `audit_account_block.py`)**: `.pb` files now count as a profile's own conversations; before, only `.db` did. A `signedOut` placeholder row on a profile with a verified own identity is no longer `identity_bleed`. The keychain secret is read only after `security unlock-keychain -p` exits `0`. `--fix` kills a process only when its executable is an Antigravity binary, not when an argument names the profile path.
- **The Visual Companion `start-server.sh` runs in the foreground under Antigravity (epic `account_safety_doc_linter_and_shared_contracts`; `start-server.sh`)**: with `ANTIGRAVITY_AGENT` set it uses `--foreground` unless `--background` is passed, and leaves the owner PID empty, so the server's 60-second owner check does not apply. Before, the owner PID could fall back to `$PPID`.
- **The quota dashboard daemon restarts when a helper module changes (epic `account_safety_doc_linter_and_shared_contracts`; `scripts/agy_quota.py`)**: before, the restart check looked at `agy_quota.py` alone. Now it fingerprints six files, including `agy_profile_pool.py`, `_process_safety.py` and `refresh_session.py`, and `check-quota --ui` replaces a daemon whose fingerprint differs.
- **Diff coverage with no measured lines, and floors rounded up (epic `quality_gate_cache_coverage_and_host_load`; `check_diff_coverage.py`)**: before, a change with no line in the `--source-ext` scope passed with `diff=100.0%`. Now it is `NOT_APPLICABLE` (`scope_unmodified`, exit `0`), lists `unmeasured_source_files`, and is never cached. Before, a baseline of `0.89026` was stored as the floor `0.8903` and the same code then failed it. Now percentages are truncated down from the line counts, and `--write-package-floors <output.json>` writes truncated floors.
- **Stopping a dispatch ends the whole worker tree (epic `dispatch_supervision_pool_and_full_auto_safety`; `scripts/_process_safety.py`, `scripts/agy_dispatch.py`)**: a timeout, `SIGTERM`, `SIGHUP` or Ctrl-C sends `SIGTERM`, then `SIGKILL`, to every descendant of the worker in `1.5` s, before the lease or lock is released. After `5` s without output, the idle-stall check also counts process activity, changed files under `--cwd` and this dispatch's transcript. Exit `137` or `143` after `pkill` or `killall` is reported as `reason="self_kill_suspected"`. A new review and `d3nexus worktree-gc --apply` remove `.worktrees/*-review-<pid>` worktrees of dead processes.
- **Slot commands refuse a directory that is not the slot's own worktree (epic `dispatch_supervision_pool_and_full_auto_safety`; `manage_worker_pool.py`, `lifecycle_runner.py`)**: `sync` (also with `--force-reset`), `triage-fix`, `finalize-slot` and the runner's task finalize stop with `SLOT_NOT_A_WORKTREE` before any git command.
- **Reviews in a side worktree are found, and an unfinished review is not converged (epic `tasks_dashboard_parallel_telemetry_and_timing`; `tasks_server.py`, `check_tasks.py`)**: before, only `.worktrees/<epic slug>` and the main checkout were read. Now any linked worktree with an untracked or modified review file of the epic is read too, and the copy with the highest verdicted round is used. The pipeline status now reads `*_round_N.md` files, treats `REVISE` as changes required, and never reports a round with an empty or placeholder verdict as `converged`.
- **Web harness, UI audit, `--rfc`, land title and SDD workspace (epic `quality_providers_bootstrap_and_stage4_integration`; `run_playwright_harness.py`, `audit_ui_state_and_styles.py`, `sync_contracts.py`, `sdd-workspace`)**: `--test-cmd` now passes dashed child flags such as `--no-install` through. The audit skips `.next`, `.svelte-kit` and `.nuxt`, accepts doubled Vietnamese words such as `song song`, scans `*.js` and `*.ts`, and checks a standalone page against the stylesheets it links. `--rfc` takes several ids in one flag. `land --title` accepts a hyphen in the scope. `sdd-workspace` returns one workspace under the primary checkout for every linked worktree.
- **Task-contract parsing (epic `readiness_packaging_and_contract_parser_hardening`; `task_contract.py`, `check_task_contract.py`)**: a row that starts with the builtin `test` no longer protects a tracked `test/` directory. Python `lint` and `type_check` rows match when launched as `$VENV/bin/ruff`, `python3 -m mypy`, `poetry run` or `env VAR=value`. Inline code after `-c` or `-e` is not scanned for paths. Row paths match `(new)` globs, and a `(new)` directory grounds the files below it. An unparseable `Allowed files:` bullet fails; before, it cut the list silently. Backticked `Integration test roots:` are read, so R6 checks them. `cargo test -p <crate> --test <stem>` counts as running `crates/<crate>/tests/<stem>.rs`.
- **Revising an epic during Stage 3 keeps its state (epic `tierc_provenance_done_gate_and_shift_left_replay`; `package_epic.py`, `task_contract.py`, `sync_task_status.py`)**: `--revise` no longer resets the heartbeat to `Stage 2: Packaged & Ready`. Condition 5 accepts `RED` evidence when at most `20` linear `.devtool/`-only commits separate it from `verify`; before, any commit forced a new `RED` run. A `done` task skips the surgical-anchor check. `sync_task_status.py` no longer pairs backticks across paragraphs, which altered inline code.
- **The runner accepts `PASS` and `READY_FOR_REVIEW` from a task-implementer (`lifecycle_runner.py`)**: before, a summary with one of these statuses failed the task with `Task <slug> returned status '<STATUS>'`, even when `verify` was `PASS`. Now they count like `DONE`. `verify`, when present, must still be `PASS`, and `head_sha` must equal the slot's `HEAD`.
- **A `required_outputs` path that cannot be read in full is never cached (`_capability_cache.py`, `gate4-speed-guide.md`)**: before, the digest silently skipped a subfolder it could not list, and a named pipe made the gate wait forever. Now an unlistable folder, a linked folder, a broken link or a named pipe gives no digest: the store step refuses with `required_output_unreadable`, and a lookup misses with `required_output_changed`.
- **Rule B low-disk kills now require current memory pressure (`scripts/macos_oom_guard.py`, `tests/test_cross_repo_oom_guardrails.py`)**:
  - Rule B treated `swap_used_gb >= 1.0` as active memory pressure, but macOS keeps swap allocated long after pressure ends, so any disk below `15 GB` was enough to kill a worker. In one host's audit log, `91` of `115` Rule B kills between 2026-12-17 and 2026-12-18 happened without a RAM shortage.
  - Low disk now kills only when `memorystatus_level <= 25` or `reclaimable_ram_pct < 15.0`: on the first tick below `5 GB` free (was `12 GB`), and on the second consecutive tick below `8 GB` (was `15 GB`). The RAM-only triggers (`memorystatus_level <= 6`, `<= 10`, `reclaimable_ram_pct < 10.0`) are unchanged.
  - Any other disk below `15 GB` emits `low_disk_warning` without a kill, and the message reports the actual swap in use. `swap_used_gb` is still recorded in the audit log.
  - The LaunchAgent runs a staged copy, so a machine that already has the guard installed must run `d3nexus oom-guard install` again after updating.
- **The quality gate and `d3nexus safe-run` follow the Rule B limits (`_host_heavy_semaphore.py`, `scripts/safe_command_runner.py`)**:
  - A capability killed by `SIGKILL` without a guard record is `BLOCKED` (`host_low_swap_disk`) only below `5 GB` of free disk under current memory pressure. Before, any disk below `12 GB` with `1 GB` of swap in use was enough, so a product failure could be reported as a host problem.
  - A kill the guard did record is reported as low disk only when Rule B saw less than `8 GB` free. Other guard kills are reported as `host_oom_guard_kill`.
  - `safe-run` still refuses to start below `10 GB` of free disk, but only under current memory pressure. Swap in use no longer blocks a run.
  - A test compares the limits of the three scripts, so they cannot drift apart again.
- **A cached `PASS` is not reused over stale build output (`_capability_cache.py`)**: the record now holds a content digest of every `required_outputs` path. Output left by another build misses with `required_output_changed` and the capability runs.
- **The gate finds its base in a repository with both `main` and `develop` (`verify_polyglot_registry.py`)**: without `--base-ref`, a configured `base_ref` or `origin/HEAD`, it uses the branch `HEAD` forked from. It is `BLOCKED` (`unresolved_base_ref`) when `HEAD` is already contained in one of the two, or when history cannot tell which one it forked from.
- **Two load-sensitive suites run one at a time at the end of `scripts/verify.sh`**: `tests/test_erif_runner_isolation_and_preflight_integration.py` and `tests/test_check_tasks_kanban_and_telemetry_fixes.py` are now in `TIMING_SENSITIVE_SUITES`, so they start after the parallel suites finish. Each had failed one full run on a busy host and passed alone on the same commit. This removes only the load that `verify.sh` itself creates; other programs on the host can still make them fail.
- **A duplicate observation id is a warning, not a failure (`scripts/observation_log_tools.py check`)**:
  - On 2026-12-19 two sessions wrote a file numbered `2473` into the shared log. One had run `d3nexus obs-next-id`; the other typed the number from a listing it had made an hour earlier. Section 10b of `scripts/verify.sh` then failed in every repository that reads that log, which failed Gate 4 of an unrelated epic.
  - `check` now prints `WARN duplicate observation id NNNN: <files>` and exits `0` when nothing else is wrong. A bad filename, a bad header, or an id that differs from the filename prefix still exits `1`.
  - `d3nexus obs-close` refuses, with exit `2`, an id that two active files share. Before, it closed and archived both, including the other session's open observation.
- **The task-observer references tell kit sessions to use `obs-new` (`skills/task-observer/references/how-to-log.md`, `observation-log.md`, `what-to-observe.md`)**:
  - The shell fallback for machines without the kit is now in `observation-log.md` only. It takes the same `flock` on `.obs.lock` as the kit and runs on macOS and Linux under bash, zsh, dash and sh. It stops when the log directory or `python3` is missing, or when the new number cannot be written to `.id-floor`.
  - The fallback runs in a subshell and has no inline comments, so it can be pasted into an interactive zsh, and a failure does not close the terminal.
  - The old fallback had no lock, and bash read a zero-padded id such as `0019` as octal, so it printed `0000`.
  - The references no longer call a duplicate id harmless: files that share an id must be edited by full name, because an `NNNN-*.md` glob rewrites both.
  - The reviews count the `TODO` placeholder that `obs-new` writes in `siblings_checked:` as a missing sibling check.

### Upgrade notes

- **`kit_foundation_hygiene_and_memory`**
  - **Existing native Android or iOS charter**: it does not gain the new globs. Run `d3nexus charter init --dry-run` and copy the missing ones; `--force` overwrites the file.
  - **`D3NEXUS_OBS_DIR` is set**: `$D3NEXUS_OBS_DIR/observation-log/` must exist, or the `obs-*` commands exit `2`. It now wins over a repository's own log.
  - **`observation_log_tools.py check` (section 10b of `scripts/verify.sh`) with `--log-dir` or `D3NEXUS_OBS_LOG`**: a missing path exits `2`; it was `0`.
  - **Tracked `skill-observations/`**: add `skill-observations/observation-log/.obs.lock` to `.gitignore`.
  - **Scripts around `--state`**: match the prefix `Recorded state for epic`. A status with `stop`, `stopped` or `quota` now keeps the pending decision.
  - **Readers of Gate 1 or 2**: use `resume_context.py --check-gate <n> --epic <epic>`; the Markdown entry may be in the worktree ledger.
- **`external_review_isolation_and_failover`**
  - **Logins**: run `claude auth login` (or log in to `codex`) for accounts that `check-quota` now shows as `NEED_LOGIN`.
  - **Task `Needs:` variables**: export them before a review. An unset one now exits `2` (`missing required task Needs env variable(s)`); before, the suite ran and failed later.
  - **Concurrent reviews**: a second `run` for the same epic and kind exits `2`.
  - **Disk**: a review needs room for one more checkout under `.worktrees/`; a blocked disk budget exits `2`.
  - **Slow reviewers**: pass `--startup-idle-timeout <seconds>`, or `0`, if a reviewer is cut off at `180` seconds.
  - **Review file readers**: your own scripts must skip `## Superseded Rounds`. Automation should pass `--expected-round-sha` to `record-decision`.
- **`account_safety_doc_linter_and_shared_contracts`**
  - **`sync_contracts.py ack`**: exits `1` with `UNCOMMITTED_HUB_CONTRACTS` when a Hub contract file is modified, untracked or differs from `HEAD`. Commit in the Hub and run `ack` again, or pass `--allow-uncommitted-hub`.
  - **`UNREPRODUCIBLE_HUB_PROOF` warning**: commit the Hub and run `ack` again to clear it. The exit code is unchanged.
  - **`sync_contracts.py check` status**: pending RFCs alone now give `PENDING_RFCS` and `has_drift: false`. `check --strict` still exits `1`; a script that tests `DRIFT_DETECTED` or `has_drift` must also read `pending_rfc_count`.
  - **`stateDiagram-v2` labels**: a transition label with `;`, `--` or `->` after the colon now fails `check_document.py` with exit `1`.
  - **`server_code_mtime`**: the `/api/status` value is a fingerprint, no longer a Unix timestamp.
- **`quality_gate_cache_coverage_and_host_load`**
  - **Base branch**: a git repository with no `origin/HEAD` is now `BLOCKED` (`unresolved_base_ref`) when it has neither a local `main` nor a local `develop`. It is also `BLOCKED` when it has both and `HEAD` is already contained in one of them, or history cannot tell which one it forked from. Set `"base_ref"` in `.agents/quality/check_quality.json` or pass `--base-ref`.
  - **Runner exit code**: `verify_polyglot_registry.py` exits `2`, not `1`, when blocked by `unresolved_base_ref`, `host_busy`, `host_low_swap_disk` or `host_oom_guard_kill`.
  - **Floor files**: a `--package-floors` entry whose `floor` is above its truncated `baseline` now ends `BLOCKED` with exit `2`. Write the file again with `--write-package-floors`.
  - **Diff coverage output**: `check_diff_coverage.py` can print `NOT_APPLICABLE:` where it printed `PASS: diff=100.0%`. A required provider with only `NOT_APPLICABLE` checks is `BLOCKED`.
  - **`required_outputs`** is opt-in: add it where a later capability needs a build output.
- **`dispatch_supervision_pool_and_full_auto_safety`**
  - **`log-decision` without `stage`**: exits `2`. Add `"stage"` to the JSON or pass `--stage <stage>`.
  - **`PIVOT_EXHAUSTED_FIX_LOOP`**: a second `FIX_LOOP` decision for the same `pivot_key` exits `2`. Escalate it.
  - **`SLOT_PRESERVED_FAILED`**: `sync`, `init` and runner `--resume` stop. For a committed `done` task run `manage_worker_pool.py finalize-slot --slot <n> --task <task_id> --resume-merge`. Otherwise save the work, then run `manage_worker_pool.py sync --slot <n> --status idle --force-reset`.
  - **`SLOT_NOT_A_WORKTREE`**: move the files you need out, delete the slot directory, run `git worktree prune`, then `manage_worker_pool.py init`.
  - **`EPIC_SLUG_MISMATCH`**: exit `1`. Pass the `--epic-slug` that matches the task metadata and the `epic/<slug>` branch.
  - **`sweep-observations` before Gate 5**: run `manage_worker_pool.py sweep-observations --epic-dir <epic_dir> --list` and record each one, or `audit_epic.py` prints `HUMAN_READ_REQUIRED: yes reasons=unswept-task-observations`.
  - **`agy` without a profile pool**: dispatches on one host profile now run one after another.
- **`tasks_dashboard_parallel_telemetry_and_timing`**
  - **Dashboard daemon**: restarting it is recommended so it loads the new scripts: `check-tasks --stop`, then `check-tasks --ui`.
  - **Default review round**: `/api/review` (`round`) and `/api/epic/history` (`round_principal`, `round_cross`) no longer return Round 1 by default. Pass the round number to get a fixed round.
  - **Epic list**: every design spec without an epic folder, plan or ledger milestone now appears as `unstarted`, and a fully ticked plan with no active worktree appears as `done`.
  - **Kit developers**: section 59 of `scripts/verify.sh` drives headless Chrome and fails, not skips, when no Chrome is found in `CHROME_BIN`, the macOS application path or `PATH`.
- **`quality_providers_bootstrap_and_stage4_integration`**
  - **`pool_mounts`**: change `"mode": "symlink"` to `"cow_copy"` on `.gradle`, `.build`, `build`, `.dart_tool` and `target` paths, or the registry is `BLOCKED` (`forbidden_symlink_pool_mount`).
  - **Mobile manifests**: remove `docs` and `.devtool` from `capability_cache.test.closure`, or validation is `BLOCKED` (`non_hermetic_test_closure`).
  - **Playwright harness**: put `--cwd`, `--web-server-cmd` and `--healthcheck-*` before `--test-cmd`. Everything after it goes to the child.
  - **Web UI audit**: new `orphaned_class` failures can appear for classes set in `*.js` or `*.ts`, and for pages using a class from an unlinked stylesheet.
  - **Rust**: a warm now deletes non-`debug` profiles idle for `14` days, `target/release` included. Set `D3NEXUS_WARM_SWEEP=0` to keep them.
  - **Flutter**: `scripts/ensure_bindings_flutter.sh` now runs at every worktree bootstrap; a failure stops it.
  - **SDD plans in a linked worktree**: move `<worktree>/.superpowers/sdd/<plan-slug>/` to the primary checkout, or export `SDD_WORKSPACE=<worktree>/.superpowers/sdd`. Otherwise the workspace starts empty.
- **`readiness_packaging_and_contract_parser_hardening`**
  - **Design and readiness checks that now fail**: fix the epic documents, then rerun `check_task_contract.py --design` and `check_epic_readiness.py`. Causes: a link to an untracked, unstaged file (R1); a Cargo `RED` row expecting `exit 1`; an unknown kit-script option; `check_bdd_traceability.py tests` without `--scenarios` and `--roots`; an unparseable `Allowed files:` bullet; an empty `## Spec Requirements` cell; a `wave-order inversion`; a `TIER-C` file in no `Integration results` command where the roots were in backticks.
  - **HLD Status still `Queued` on an epic packaged earlier**: change it by hand to `Packaged (<date>) — queued`. `package_epic.py --revise` and `--reground` do not rewrite it, and the post-write R7 check rolls the revision back.
  - **Queued epics**: run `sync_task_status.py check-prereqs`, `check-conflicts` and `promote <epic_dir>` before Gate 3.
  - **Gate 1**: reply with an explicit approval such as `spec approved`; `ok, continue` is refused.
- **`tierc_provenance_done_gate_and_shift_left_replay`**
  - **`## Spec Errata`**: `package_epic.py` exits `1` unless every bullet is a single-line `- **[SE-NN] <title>**: <text>`. Check with `package_epic.py <epic_dir> --check-only`.
  - **Readiness R1**: fails when `Allowed files` touch a `.agents/contract_map.json` domain, no task lists `.agents/contract_sync.json` or `.agents/contract_map.json` and the HLD declares no exemption; also when a `pr_impact` lockstep counterpart is not planned.
  - **`check_task_contract.py --design`**: new problems: Tier C test path without an integration token, device-bound `RED` row without a recognised `Needs:` token, single-test `TIER-C` filter without a `Covers:` id, `MEASURE` row reading an unwritten evidence file.
  - **`--profile pr`**: runs more capabilities. Opt out with `--no-fast-epic-static` or `heavy_capabilities`.
  - **`finalize-slot`**: fails when the manifest `security` capability exits non-zero.
  - **Scenario ids**: `check_bdd_traceability.py tests --results` fails on an id tagged on two tests.
  - **`replay_task_text.py --run-rows`**: exits `3` when a task has nothing to replay; before, `0`.
  - **`replay_proof.json`**: commit it by hand after `check_epic_readiness.py --replay`.
- **Changes outside the epics**
  - **agy write-mode workers run without permission checks**: every agy write-mode dispatch now carries `--dangerously-skip-permissions`. The worker is not confined to the slot or to `Allowed files`. The flag is set in `scripts/persona_config.py` and has no off switch.
  - **A load-bearing epic falls back to a same-family reviewer instead of exiting `3`**: exit `3` now means every eligible reviewer, same-family included, is spent. Pass `--strict-cross-family` yourself to keep the old rule, or check each round's `- **Family**:` line before Gate 5. The line holds `(same-family fallback)` after an `--auto-quota` fallback and `(same-family)` when `--cli` named a same-family provider.
  - **Remove dependency folders such as `node_modules` from `required_outputs`**: a listed directory that holds a linked folder is never cached.
  - **macOS OOM guard**: if `d3nexus oom-guard status` reports `plist_installed=True`, run `d3nexus oom-guard install` again after updating. The LaunchAgent runs a staged copy, so it keeps the old limits until then. A machine that updates from `1.46.0` has never had the guard and has nothing to reinstall.

### Known limitations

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

## 1.46.2 — 2026-12-17

Prevents nullable JSON sample blocks in `api_contract.md` from causing false-positive `modified_field_types` (`<type> <-> unknown`) baseline drift during scoped `sync_contracts.py check --rfc <ID> --ignore-unacked-out-of-scope --strict` checks.

### Fixed

- **Nullable JSON sample type preservation in shared-contract audits (`skills/sync-shared-contracts/resources/scripts/sync_contracts.py`, `tests/test_phase3_watchdog_se12_and_c7.py`)**:
  - Merges inferred JSON field types across multi-block and array examples without allowing `null` (`unknown`) samples to clobber concrete field types (`string`, `integer`, `number`, `boolean`, `array`, `object`), and treats `<type> <-> unknown` nullable sample transitions as non-breaking under `--ignore-unacked-out-of-scope` while still rejecting concrete wire-type breaks (`string -> integer`).

---

## 1.46.1 — 2026-12-17

Ships cross-repo process-group (`PGID`) isolation, host-wide `fcntl.flock` test concurrency governance, multi-stack `PreToolUse` command guards, shift-left DOM mock memory hygiene checks, and centralized 6-stack macOS userland OOM protection (`Obs 2436`).

### Added

- **Generic cross-repo safe command runner & Node test wrapper (`scripts/safe_command_runner.py`, `skills/web-quality-check/resources/scripts/run_safe_node_test.py`, `bin/d3nexus`; `Obs 2436`)**:
  - Adds `d3nexus safe-run` supporting 7 stack profiles (`raw`, `node`, `playwright`, `pytest`, `flutter`, `xcodebuild`, `gradle`), XNU pre-flight memory and active-swap pressure checks (`Exit 75`), a unified 8-slot `fcntl.flock` pool at `/tmp/d3nexus-test-slots-<uid>/` (with nested `D3N_SAFE_RUNNER_HELD_DIR` re-entrancy protection and non-destructive `/tmp/d3nexus-node-test-slots-<uid>` symlink unification), adaptive `0.5s -> 0.2s` `PGID` RSS ceiling enforcement (`Exit 137`), `stderr`-only diagnostics preserving byte-clean `stdout` for LCOV reporters, and unconditional `finally: os.killpg(pgid, signal.SIGKILL)` teardown.
- **Global plugin `PreToolUse` command guard & static test memory hygiene linter (`hooks/pre_tool_command_guard.py`, `hooks.json`, `hooks/hooks.json`, `skills/web-quality-check/resources/scripts/check_test_memory_hygiene.py`)**:
  - Intercepts unsupervised test invocations across both Antigravity camelCase protojson (`run_command`) and Claude Code `Bash` hook manifests (failing open on internal errors), hard-denying infinite timeouts (`0`/`none`) and unbounded worker flags (`--test-concurrency=0`, `pytest -n auto`/`logical`/`> 4`, Playwright `--workers > 4`, Flutter `--concurrency > 4`, `xcodebuild` `> 2` workers/simulator clones, Gradle `--max-workers > 4`) while idempotently rewriting raw top-level test runs through `run_safe_node_test.py` or `safe_command_runner.py`.
  - Adds `check_test_memory_hygiene.py` (`test_hygiene` in `web-quality.schema.json`, `web-quality.template.json`, and `scaffold_quality_manifest.py`) detecting enumerable cyclic DOM mock edges (`HLT-DOM-MOCK-ENUM`) and ungrouped multi-process test runner `subprocess` calls (`HLT-SUBPROC-PGID`).
- **Centralized 6-stack macOS OOM circuit breaker (`scripts/macos_oom_guard.py`, `scripts/_process_safety.py`, `bin/d3nexus`)**:
  - Adds `d3nexus oom-guard {check-once,daemon,install,uninstall,status}` preserving wide `ps -axww` sampling, `pwd.getpwuid(os.getuid()).pw_dir` real-home resolution, `44.0 GB` `Protected + Tier 3` budget step-down (`3,072 -> 1,024 MB`), active-swap low-disk immunity, and single-PID Tier 3 shedding, while carving out `XCODE_CLI_WORKER_BINS` (`swift-frontend`, `swiftc`, `clang`, `clang++`, `xcodebuild`, `sourcekit-lsp`) under `/Applications/Xcode*.app/Contents/Developer/{Toolchains,usr/bin}/`, classifying `dart`/`flutter_tester`/`GradleWorkerMain` in Tier 2, Dart LSP/`sourcekit-lsp` in Tier 3a, and `GradleDaemon`/`KotlinCompileDaemon` in Tier 3b.

---

## 1.46.0 — 2026-12-17

Ships four lifecycle-hardening and operational epics (`project_charter_backpressure`, `verification_and_ledger_hardening`, `merged_red_team_review_consolidation` under `ADR 0002`, and `lean_factory_workflow_hardening`). Consolidates standalone `--kind critic` passes into two-round cross-family Merged Red-Team Principal and Cross-Model Reviews under `ADR 0002` (epic `merged_red_team_review_consolidation`), enforcing cross-family candidate routing with fail-closed `exit 3` protection on load-bearing epics, two-phase Red-Team + contract audit prompts, Round 2 Shared-State Symmetry, Full Auto Anti-False-Oppose gating, and single SHA-bound review records without post-convergence JSON commits. Introduces `.agents/config/charter.json` and the `BACK_PRESSURE:` check before Stage 3 with limit `3` epics awaiting finish (epic `project_charter_backpressure`), hardens read-only UTC gate-ledger scans, nested `proof_keep_globs`, and clean-tree exemptions (epic `verification_and_ledger_hardening`), and adds unified selective `task-reviewer` gating, kit worktree isolation, clean detached-worktree release verification, and on-demand `d3nexus charter`, `d3nexus doctor`, and `d3nexus tune` CLIs (epic `lean_factory_workflow_hardening`).

### Added

- **Lean Factory workflow hardening & operational CLIs (epic `lean_factory_workflow_hardening`; `scripts/_task_review_policy.py`, `scripts/project_charter.py`, `scripts/doctor.py`, `scripts/tune_lifecycle.py`, `bin/d3nexus`, `scripts/verify.sh`)**:
  - **Unified selective `task-reviewer` policy (`Obs 2392`)**: centralizes `ALLOWED_REVIEW_TIERS` (`"full"`, `"standard"`, `"skip"`), canonical 4 `HIGH_RISK_LABELS` (`security`, `architecture`, `concurrency`, `contract`), `count_non_test_production_modules` (excluding ordinary docs outside `charter.behaviour_doc_paths`), and `needs_task_review` in `scripts/_task_review_policy.py`, enforcing frontmatter `review_tier` validation in `check_task_contract.py`.
  - **Stack-aware `d3nexus charter` CLI (`show` / `validate` / `init`), `quota-check` resets (`Obs 2418`), & `check-tasks` badge**: adds `d3nexus charter` to inspect, validate, and scaffold matched-glob `.agents/config/charter.json` files across Rust, Python, Flutter, and plugin layouts; surfaces `5h`/`7d` reset countdowns in `dev_config.py quota-check` (`resets` in JSON, preserving `quota_line` verbatim) plus cached `quota_snapshot` on gate/checkpoint heartbeats; displays `Charter: tier=<tier> | Back-Pressure: <status> (<awaiting>/<limit>)` in `check-tasks` single-repo cards.
  - **Sub-2-second pre-flight `d3nexus doctor` (`Obs 2402`)**: runs five local read-only checks (`charter`, `quality_manifests` including production auxiliary files `coverage_floors.json`, `standards_catalog.json` with `standards` or `rules`, `semver-baseline.json`, and `relocation_shims.json`, `workspace_hygiene`, `base_branch`, `review_and_quota` with offline-default cached quota and `--live-quota` opt-in) and prints `DOCTOR: status=<ok|warn|fail> ...`.
  - **Read-only post-merge `d3nexus tune` advisor**: analyzes Comprehension Drift hotspots, `ADR 0002` review telemetry (`avg_code_rounds`, `unbacked_oppose_rate`, `round2_new_regressions`), and `task-reviewer` observation density without mutating the repository or opening `*.vi.md`, emitting `TIGHTEN | HOLD` proposals and `TUNE: status=<ok|attention> ...`.
  - **Portable CLI & Section `"51"` verification**: registers `charter`, `doctor`, and `tune` alphabetically in `bin/d3nexus` and registers all six `tests/test_lfwh_*.py` suites under Section `"51"` of `scripts/verify.sh`.
- **Merged Red-Team Review consolidation (`ADR 0002`, epic `merged_red_team_review_consolidation`; `personas.default.json`, `persona_config.py`, `dev_config.py`, `run_external_review.py`, `audit_epic.py`, `critic_review.py`, `full_auto_mode.py`, `resume_context.py`, `lifecycle_runner.py`, `principal-review-prompt.md`, `external-review-prompt.md`)**:
  - **Cross-family routing & load-bearing fail-closed guard (`Observation 2415`)**: `run_external_review.py --auto-quota` partitions `review.provider_priority` cross-family first (excluding `design_families`, plus `programmer` family in Stage 3/4 when distinct cross-family providers exist; unknown-family models are skipped). On epics touching `.agents/config/charter.json` `load_bearing_paths` (Stage 2 `R10` or Stage 3/4 diff), exhausting all cross-family candidates fails closed with `exit 3` (`EXIT_CANDIDATES_EXHAUSTED`) without invoking same-family providers; non-load-bearing fallback emits an explicit `stderr` warning and records `- **Family**: <family> (same-family fallback)` and `- **Skipped**:`.
  - **Two-phase Merged Red-Team prompts & 2-round convergence cap with Round 2 Shared-State Symmetry**: lowers default `max_principal_review_passes` and `max_cross_model_review_passes` from `3` to `2`, prepends **Phase A — Red-Team / Adversarial Critique** (`Position: approve | concerns | oppose`, `Strongest-Objection`, `Top-3-Risks`) ahead of **Phase B — Contract, Dynamic Probing & Traceability Audit**, adds Rule 4 (**Shared-State & Sibling-Reader/Writer Symmetry Rule**) in `delta_round_context()`, and emits `CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)` when open `Important` blockers survive Round 2 (replacing `AUTO_PASS_FINAL_SWEEP`).
  - **Full Auto Anti-False-Oppose Guard & Gate 2 stamp simplification**: under armed `d3nexus:full-auto-on`, triggers Hard-Halt Safety Floor `REVIEW_OPPOSE_CRITICAL` if and only if `Position: oppose` accompanies `>= 1` `Critical` finding (logging `REVIEW_OPPOSE_NON_CRITICAL` / `REVIEW_CONCERNS_RECORDED` rule entries and continuing when `0` `Critical` findings exist), removes post-convergence `_run_critic_step` commits from `lifecycle_runner.py`, and drops the pre-Gate-2 `critic_design.json` requirement from `resume_context.py --gate 2 --by full-auto` while keeping `client-production` load-bearing refusal and historical `DESIGN_CRITIC_*` report rendering intact.
  - **Single SHA-bound audit flags, Gate 5 `review-report`, & historical fallback**: `audit_epic.py` renders `### Red-Team Review` and emits `review-concerns`, `same-family-review`, and `review-missing` (ordered after `load-bearing-path`; accepting `--review-not-due` alongside `--critic-not-due`, and honoring `Post-Sweep-SHA` on minor sweeps) directly from `review_results.md`, with read-only fallback to historical `critic_review.json` on archived epics. `run_external_review.py review-report` (`critic-report` alias) renders `**Red-Team Review**` + `**Least-Confident Decisions**`.
  - **Stage 1 opt-in cross-family pointer (`Observation 2417`)**: `skills/dev-brainstorming/SKILL.md` states that Role 1.0 is the default second viewpoint at Gate 1 and documents opt-in `run_external_review.py run --kind principal --doc <spec_path> --base <base_branch> --auto-quota`.
  - **Migration & deprecation notes (`ADR 0002`)**: standalone `run_external_review.py run --kind critic`, `critic-eligibility`, and `critic-decision` exit `2` with an `ADR 0002` migration message without calling providers. Existing `review.critic_priority` entries in global/project `personas.json` load non-fatally with a deprecation warning and clear via `dev-config review critic-priority --reset` (setting new lists exits `2`; `dev-config review` and `status` now print `Cross-family review eligible:`).
- **Back-pressure check, `d3nexus back-pressure` (`scripts/back_pressure.py`, `bin/d3nexus`, `lifecycle_runner.py`)**:
  - Counts epics whose latest primary-checkout Gate 4 entry is not `REVOKED` and whose primary-checkout HLD `Status` does not begin with `done` (default limit `3`, overridden by `max_epics_awaiting_finish`), printing one `BACK_PRESSURE: status=<ok|warn|stop> awaiting=<n> limit=<m> tier=<tier|none> epics=<slug,slug|none> release=<none|recorded>` line without modifying the gate ledger.
  - Warns (exit `0`) when a lenient repository reaches the limit in interactive mode, and stops (exit `2`) on tier `client-production`, under armed Full Auto Mode, or on an invalid charter or unreadable ledger. Role 1.0 can release a full queue for one epic with `--release --confirm-text "<words>"`.
  - Runs at Gate 2 confirmation, on fresh Stage 3 entry, and once per epic in `lifecycle_runner.py` before Stage 3 (halting with `BACK_PRESSURE_STOP`, disarming Full Auto Mode, and leaving the stage at `implementation` so a re-run after release and re-arm needs no `--reset-stage`).
- **Project charter and readiness rule `R10` (`scripts/project_charter.py`, `check_epic_readiness.py`, `.agents/config/charter.json`, `templates/charter.json`)**:
  - Parses and validates `.agents/config/charter.json` (`schema_version`, `tier`, `load_bearing_paths`, `behaviour_doc_paths`, `max_epics_awaiting_finish`) fail-closed; absent charters are reported explicitly and fall back to defaults.
  - Readiness rule `R10` reports the charter summary, warns on globs matching no tracked file, and fails any non-done task whose `Allowed files` may edit a load-bearing path unless it carries `review_tier: "full"`.
  - Ships the kit's own `.agents/config/charter.json`, `templates/charter.json`, and the reference page `skills/dev-lifecycle/references/project-charter.md`.
- **Audit reason code `load-bearing-path` and Gate 5 diff notice (`audit_epic.py`, `lifecycle_runner.py`)**:
  - Adds the `Load-bearing paths` audit section before `Critic`, checks both merge base and `HEAD` charters (including `.agents/config/charter.json` and merge-only changes as `(merge) <path>`), writes `load_bearing` to `epic_audit.json`, and appends `load-bearing-path` before the critic codes in `HUMAN_READ_REQUIRED:` without altering `Result:`.
  - Both single-epic and unified Gate 5 reports print `This epic changed load-bearing paths; read these diffs line by line:` followed by the changed paths, and note when commits landed after the audit.
- **Shared production classifier for `behaviour_doc_paths` (`scripts/project_charter.py`, `critic_review.py`, `design_risks.py`)**:
  - `project_charter.is_production_path` classifies documentation files matching `behaviour_doc_paths` as production for critic eligibility and `R9` oracle ordering while keeping `.devtool/`, `*.vi.md`, tests, and negative-proof exemptions unchanged.
- **Full Auto Gate 2 stamp refusal (`scripts/resume_context.py`)**:
  - Refuses `--gate 2 --by full-auto` on tier `client-production` whenever any task of the epic may edit a load-bearing path, and refuses the stamp on every tier when the charter is invalid; Role 1.0 stamps Gate 2 for such epics.

### Changed

- **Runner review idle floor, worktree `bin/d3nexus` isolation, linked-worktree `--complete`, & `release.sh --local-only` (`lean_factory_workflow_hardening`; `Obs 2422, 2423, 2424`)**:
  - `lifecycle_runner.py` bootstraps `sys.path` for `scripts/` and `skills/dev-implementation/resources/scripts/`, delegates task-review gating to `_task_review_policy.py`, and clamps `--idle-timeout` forwarded to `run_external_review.py run` to `>= 1800.0 s`.
  - `agy_dispatch.inject_worktree_kit_env` (applied in both `agy_dispatch.py` and `lifecycle_runner.py`) prepends `<cwd>/bin` to `PATH` and sets `D3NEXUS_KIT=<cwd>` only inside kit worktrees, preventing global-plugin skew without hijacking consumer repositories.
  - `resume_context.py --complete --workspace-root <worktree>` writes `PROJECT_LEDGER.md` and `docs/superpowers/*` updates inside the linked worktree while keeping the primary checkout clean.
  - `scripts/release.sh` replaces `git add -A` with explicit release-artefact staging (`git commit --only -- "${RELEASE_PATHS[@]}"`), verifies candidate release artefacts inside a clean temporary detached `git worktree` whenever exempted bookkeeping files are dirty or `--allow-dirty` is passed (aborting fail-closed on unexempted dirty paths otherwise), and adds `--local-only` to skip `git push` and sync local plugin/marketplace clones directly from the local checkout.
  - `agy_dispatch.py` applies a `>= 30.0 s` pre-first-byte `startup_idle` floor for cold subprocess startup under parallel load, `check-tasks` loads sibling helper modules via explicit `spec_from_file_location` paths to prevent `sys.path` shadowing, and `scripts/verify.sh` runs timing-sensitive reentrancy suites (`TIMING_SENSITIVE_SUITES`) in a dedicated serial tail after parallel workers finish.
- **Nested built-in `proof_keep_globs` (`_stack_lifecycle_registry.py`)**:
  - Updated built-in Rust, Android, and iOS slash-containing keep globs to `**/.cargo/config.toml`, `**/gradle/**`, and `**/*.xcodeproj/**` so negative-proof revert planning keeps both root and nested workspace/mobile build files while preserving root-anchored semantics for custom manifest slash globs without `**/`.
- **Read-only gate-ledger scan and UTC timestamp sorting (`scripts/resume_context.py`, `scripts/back_pressure.py`, `skills/check-tasks/resources/scripts/check_tasks.py`)**:
  - `resume_context.scan_gate_ledger` is now purely read-only (merging `.devtool/state/gate_ledger.jsonl` and `.devtool/GATE_LEDGER.md` in memory with `open("r")` and best-effort `LOCK_SH`, plus read-only `OSError` guards around `ensure_ledger` and legacy storage migration) so read-only harvests no longer raise `PermissionError` inside sandboxed or read-only checkouts.
  - Unified chronological UTC timestamp sorting across `resume_context.py`, `back_pressure.py`, and `check_tasks.py`; `back_pressure.py` now fails closed (exits `2` with `status=stop`) whenever `gate_ledger.jsonl` or `GATE_LEDGER.md` holds an unparsable ISO-8601 timestamp.
- **Per-signal hermetic host-gate defaults and design-time `scripts/verify.sh` row warning (`_host_heavy_semaphore.py`, `gate4-speed-guide.md`, `check_task_contract.py`, `check_epic_readiness.py`)**:
  - Under `VERIFY_SH_ACTIVE=1` or pytest, `D3NEXUS_HOST_LOAD_MAX` and `D3NEXUS_HOST_MEMORY_GATE` each default to off (`0`) independently and remain off unless that specific variable is set explicitly.
  - `check_task_contract.py --design` and `check_epic_readiness.py` (`R1 WARN`) now warn when `RED`, `GREEN`, or `REGRESSION` task rows directly or indirectly invoke full `scripts/verify.sh` (including through `bash -c` / `env -S` wrappers) without `VERIFY_SH_ACTIVE=1` or `--static-only`.
- **NUL-delimited review dirty check (`run_external_review.py`)**:
  - `status_lines()` now runs `git status --porcelain -z --untracked-files=all` and exempts `build/reviews/`, `build/quality/`, and `.devtool/logs/` per file path, so wholly untracked, un-ignored `build/` directories holding only quality or review receipts no longer collapse to `?? build/` and block review admission.
- **Fast-path Gate 4 critic metadata rebinding and clean-tree symmetry (`verify_polyglot_registry.py`)**:
  - `_is_rebind_allowed_metadata_path` now allows `.devtool/epic/<slug>/critic_measurement.md`, `critic_review.json`, and `critic_design.json` during `--rebind-if-code-unchanged`.
  - `_is_clean_check_exempt` now exempts `build/quality`, `build/reviews`, and `.devtool/logs` (and paths beneath them) from the Gate 4 clean-working-tree check, aligning `--mark-gate4-complete` and `--rebind-if-code-unchanged` with `run_external_review.py` and `prove_epic_tests.py` in repositories without `.gitignore` while still rejecting other untracked files under `build/`.

### Upgrade notes

- **Standalone `--kind critic` & `review.critic_priority` (`ADR 0002`)**: remove any manual `run_external_review.py run --kind critic`, `critic-eligibility`, or `critic-decision` invocations from custom scripts (`exit 2`); Red-Team critique now runs automatically inside `principal` and `code` reviews. Existing `review.critic_priority` keys in `~/.d3nexus/personas.json` or `.agents/config/personas.json` remain non-fatal and can be removed with `python3 <kit>/scripts/dev_config.py review critic-priority --reset [--scope global|project]`.
- **Onboarding `.agents/config/charter.json`**: scaffold a matched-glob charter in each repository with `d3nexus charter init --tier <client-production|oss|internal-tool|spike>` and verify repository health with `d3nexus doctor`. Any unpackaged task touching a charter `load_bearing_paths` glob must declare `review_tier: "full"` (`R10`).
- **Pre-Stage-3 queue back-pressure**: on `tier: "client-production"` (or under armed `d3nexus:full-auto-on`), `d3nexus back-pressure --epic <slug>` stops (`exit 2`) once `3` Gate-4-approved epics remain unmerged/unmarked `Done` on the base checkout. Finish Stage 4 (marking the primary-checkout HLD `Status: Done`) or record a one-epic Role 1.0 override via `d3nexus back-pressure --epic <slug> --release --confirm-text "<words>"`.

---

## 1.45.0 — 2026-12-14

Makes the lifecycle check its claims instead of accepting them (epic `verification_integrity`): Gate 4 proves that every RED test fails without the epic's production change, pre-existing tests are locked against modification, failures that used to pass silently now fail, and every audit ends with one computed `HUMAN_READ_REQUIRED:` line that opens the Gate 5 prompt. It also adds design-time risk prompts: readiness rule `R9` for an HLD's design-risk sections, and a critic from another model family whose position Gate 5 shows.

### Added

- **Negative-test proof, `d3nexus prove-tests` (`prove_epic_tests.py`, `proof_revert.py`, `proof_workspace.py` in `skills/dev-implementation/resources/scripts/`)**:
  - Runs the RED row of every done task twice in a detached proof worktree under `<primary checkout>/.worktrees/<name>-proof`: a control run at HEAD, then a revert run after the epic's production files are restored to the merge base. The pair of exit codes gives the row `PROVEN`, `NOT_PROVEN`, `UNPROVABLE`, `BLOCKED` or `EXEMPT`. The worktree links the epic worktree's build caches, is removed on exit and leaves only the receipt `build/quality/negative_proof.json`.
  - A control run that ran no tests is `BLOCKED`; a `BLOCKED` receipt is never reused; when an unsplittable Rust file (a `#[cfg(test)]` or `#[test]` item outside one trailing test module) was reverted whole, failing `rust` rows are `UNPROVABLE`, and the file is locked whole by the existing-test lock, so the remedy is to move its tests into one trailing `#[cfg(test)]` module.
  - The last stdout line is `NEGATIVE_PROOF: status=<PASS|FAIL|BLOCKED> mode=<enforce|report|adhoc> proven=<n> not_proven=<n> unprovable=<n> blocked=<n> exempt=<n> cached=<yes|no>`. Epic mode refuses a dirty candidate with `BLOCKED` `working tree not clean` before it looks for a reusable receipt, so a dirty tree replaces a still-valid `PASS` receipt with a `BLOCKED` one. `--command "<test command>"` proves one command with no task contract and writes no receipt; there `UNPROVABLE` and `NOT_PROVEN` both map to `FAIL`, while epic mode lets `UNPROVABLE` pass and raises the human-read flag.
  - Rules: `skills/dev-implementation/references/gate4-semantic-integrity.md`.
- **Existing-test lock and the `(amend)` marker (`task_contract.py`, `check_task_contract.py`, `run_task_checks.py`, `audit_epic.py`)**: a test that exists at the merge base, and the inline tests of a pre-existing `.rs` file, cannot be changed, deleted, renamed or given a skip marker unless the task's `Allowed files` bullet for that exact path carries `(amend)` and a reason after the dash. `(new)` and `(amend)` are annotation tokens only before the dash; text after the dash is the reason and is never parsed for tokens. The SCOPE row reports `existing test modified without (amend): <path>`; the audit is the authority because it also sees review-fix commits. `check_task_contract.py --design` rejects `(amend)` without a reason, together with `(new)`, on a glob, on a path that does not exist or on a path that is not a test. Implementers and fixers stop and report instead of editing a locked test; only Role 2.1 adds the bullet. `--design` emits no RED and GREEN same-command warning; the proof's control run enforces that property at Gate 4.
- **Fail-closed fixes and verdict lines (`run_task_checks.py`)**: a RED row that exits 126 or 127 is `FAIL` with `command could not run (exit <n>)` for every stack, and `audit_epic.py` rejects recorded RED evidence with those exit codes. `red`, `measure` and `verify` end with `TASK_CHECKS: mode=<mode> result=<PASS|FAIL> passed=<n> failed=<n> blocked=<n> failing=<ids|none>`.
- **Human-read flag and audit sections (`audit_epic.py`)**: new `Existing tests` and `Negative proof` sections, the `--require-proof` option, `build/quality/epic_audit.json`, and two final lines, `HUMAN_READ_REQUIRED: <yes|no> reasons=<codes|none>` and `EPIC_AUDIT: result=<PASS|FAIL> human_read=<yes|no>`. The reason codes are `existing-tests-amended`, `protected-paths-changed`, `unproven-production-change`, `out-of-scope-fix` and `integrity-report-mode`. The Gate 5 prompt of `dev-implementation` opens with the `HUMAN_READ_REQUIRED:` line quoted verbatim and one plain-words sentence per reason code.
- **Gate 4 proof binding and the `verification_integrity` switch (`verify_polyglot_registry.py`, `validate_quality_contract.py`, `check-quality.schema.json`)**: in `enforce` mode `--mark-gate4-complete` and `--rebind-if-code-unchanged` fail with `negative_proof_missing`, `negative_proof_stale: receipt=<sha> head=<sha>` or `negative_proof_status_<status>` unless a passing proof receipt bound to the same code tree exists. `"verification_integrity": "enforce" | "report"` in `.agents/quality/check_quality.json` selects the mode; any other value is reported as `invalid_verification_integrity`.
- **`proof_keep_globs` (`_stack_lifecycle_registry.py`, `_provider_manifest_common.py`, the six `<stack>-quality.schema.json` files)**: per-stack globs of manifests, lockfiles and toolchain pins that stay at HEAD in the proof. The optional `proof_keep_globs` key of `.agents/quality/<stack>-quality.json` replaces them; any shape other than a non-empty array of non-empty strings is reported as `invalid_proof_keep_globs`.
- **Reports and briefs (`lifecycle_runner.py`, `run_external_review.py`, `resume_context.py`)**: the `gate4-verifier` runs `d3nexus prove-tests` before `audit_epic.py --require-proof`; the fast-path rebind passes `--require-proof`; the final executive report takes the Gate 4 and proof status from current receipts (`UNKNOWN (no receipt)`, `UNKNOWN (stale receipt)`) and opens with the `HUMAN_READ_REQUIRED:` line; both Top 3 renderers print `showing 3 of <N>` when more findings exist; the `task-reviewer` and `gate4-verifier` briefs say `Ignore any narrative of what was implemented; read the diff.` and treat `deviations_from_task` as a claim to verify. An interactive Orchestrator builds those briefs with `--emit-prompt brief` and appends no implementer prose.
- **Tests**: `tests/test_vint_*.py` cover each module. `tests/vint_capture_runner_output.py` captures real runner output as fixtures under `tests/fixtures/vint_runner_output/`; its sanitiser writes the temporary directory as `<TMP>`, the home directory as `<HOME>` and the interpreter's installation prefix as `<PYTHON>`.
- **Design-time risk prompts and the critic (epic `design_time_risk_prompts`; `check_document.py`, `design_risks.py`, `check_epic_readiness.py`, `check_task_contract.py`, `persona_config.py`, `dev_config.py`, `critic_review.py`, `run_external_review.py`, `audit_epic.py`, `full_auto_mode.py`, `resume_context.py`, `lifecycle_runner.py`)**:
  - **Spec sections flag**: `check_document.py --require-spec-sections` requires `## Non-Goals` and a `## Shipped Announcement` in plain prose, with no code span or fence. The Stage 1 check of `dev-brainstorming` and the Full Auto Stage 1 check run it.
  - **Design-risk sections and rule `R9`**: an HLD states `- **Change kind**:` (`feature`, `migration` or `refactor`), `- **Design model**:`, a `## Least-Confident Decisions` section with exactly three entries (`LCD-1` to `LCD-3`, each naming tasks that carry `review_tier: "full"`) and, for a `migration` or `refactor`, a `## Behaviour Oracle`. `check_epic_readiness.py` checks them as rule `R9` and prints a `DESIGN_RISKS` block that the Principal Review attacks first and that `dev-designer` quotes at Gate 2. Reference: `skills/dev-designer/references/design-risk-sections.md`.
  - **RED-row warning (`check_task_contract.py --design`)**: a task whose `Allowed files` are all tests and that has a RED row now warns `RED row has no production file to fail on`, only when the run reports no other problem; the exit code is unchanged.
  - **Model families and `review critic-priority`**: a model identifier maps to the family `anthropic`, `openai`, `google` or `local`, and a catalogue entry may set `family` (`dev-config models add --family`). `dev-config review critic-priority <entries> [--scope global|project]` (and `--reset`) sets `review.critic_priority`, the accounts the critic may spend; `review` and `status` print a `Critic eligible:` line. Reference: `skills/dev-config/references/critic-settings.md`.
  - **The critic**: after Cross-Model Review converges, a reviewer from another model family argues against the change once per code tree (kind `critic` of `run_external_review.py`, with the commands `critic-eligibility`, `critic-decision` and `critic-report`). It writes `critic_review.json` or `critic_design.json`, has no fix loop and never fails Gate 4. The audit prints a `Critic` section and the reason codes `critic-concerns` and `critic-missing` in the `HUMAN_READ_REQUIRED:` line, the Pre-Review Gate passes `audit_epic.py --critic-not-due`, and both Gate 5 reports print the critic positions and the three least-confident decisions. Reference: `skills/dev-implementation/references/critic-review.md`.
  - **Full Auto design pass**: under armed Full Auto Mode the critic reads the design before any task file exists. `concerns` and a missing pass write the ledger triggers `DESIGN_CRITIC_CONCERNS` and `DESIGN_CRITIC_MISSING` and continue; `oppose` without an overrule is the sixth hard-halt code, `DESIGN_CRITIC_OPPOSE`, which disarms Full Auto Mode, and `--gate 2 --by full-auto` is refused without an outcome for the current design.
  - **Behaviour change for existing users**: an unpackaged HLD without a `- **Change kind**:` line now fails readiness (`R9`); add the line, the `Design model` line and the three least-confident decisions before the next readiness run. A packaged HLD without the line stays valid and prints the `NOTE` `legacy HLD — design-risk sections not required`.
  - **Tests**: `tests/test_dtrp_*.py`, registered in section 47 of `scripts/verify.sh`.

### Changed

- **Routing globs never classify a `.rs` file as a test path (`_stack_lifecycle_registry.py`, SE-25)**: a project's `test_routing` globs count as test paths for the lock and for the proof, except for `.rs` files, where only the built-in rule applies, such as a file under a `tests/` directory. Workspaces that list source globs like `crates/*/src/**/*.rs` under `canonical_test_globs` no longer have every Rust source file kept at HEAD by the proof or reported as a modified test. A Rust integration test kept in an unconventional directory is reverted with the code and its row is `UNPROVABLE`, which raises the flag.
- **Review dirty check (`run_external_review.py`)**: `status_lines()` also ignores every path under `build/quality/`, so the audit receipt no longer stops a review. It cannot skip a wholly untracked, non-ignored `build/` directory, which git lists as the single entry `?? build/`; git-ignore `build/`.

### Upgrade notes

- **Epic in flight**: set `"verification_integrity": "report"` in `.agents/quality/check_quality.json` until that epic lands. The proof and the lock then disclose and never block, and the flag reads `yes` with `integrity-report-mode` whenever something would have failed.
- **First Gate 4 after the upgrade**: in `enforce` mode a Gate 4 receipt certified by an earlier release cannot be rebound with `--rebind-if-code-unchanged` until `d3nexus prove-tests` has written a passing receipt, so that Gate 4 takes the full path.
- **Readiness rule R9**: an unpackaged HLD without a `- **Change kind**:` line now fails readiness; add that line, the `Design model` line and the three least-confident decisions (`skills/dev-designer/references/design-risk-sections.md`) before the next readiness run. Packaged HLDs print a `NOTE` and stay valid.
- **Rollback**: reverting the epic restores 1.44.2 behaviour. The 1.44.2 grammar does not accept `(amend)`, and `parse_allowed_files` stops at the first bullet it cannot parse, so remove the marker from every task file that uses it.

---

## 1.44.2 — 2026-12-13

Adds a stale Cargo unit sweep to `warm-base --stack rust`, so the base checkout's `target/debug` stops keeping every hash generation between warms (observation `#2390`).

### Added

- **Stale Cargo unit sweep in `warm-base --stack rust` (`scripts/_worktree_storage.py`, `#2390`)**:
  - After the warm steps succeed and before the stamp is written, still under the warm lock, `sweep_stale_rust_units()` removes the entries of `target/debug/{deps,examples,build,.fingerprint}` whose unit hash no warm step used, and the `target/debug/incremental` directories those units wrote. A `.fingerprint` directory goes only together with a hashed artifact of the same unit. Only `target/debug` of the base checkout is swept: pool slots, other profile directories (`target/release`, `target/llvm-cov-target`, `target/<triple>`) and the `dart` stack are untouched.
  - The live units come from Cargo: the `build`, `test` and `clippy` steps now run with `--message-format=json-render-diagnostics` and their stdout is captured, while diagnostics still reach the warm log on stderr. Cargo lists every unit of a build there, fresh or rebuilt, so the age of a file plays no part. Cargo reports a root binary, example, proc-macro or static library only by its uplifted path, which on macOS is a copy and not a hard link; the sweep matches it to its `deps/<name>-<hash>` twin by content, where `<name>` is the crate name, so hyphens in the target name are underscores there.
  - An `incremental` directory is removed when its object or metadata files are hard links to a removed unit and to no kept one. A directory without such links (check-mode binary and test units) is removed only when its mtime falls inside the compile window, from `invoked.timestamp` to the fingerprint file, of a removed unit of the same crate and of no kept one. Anything else stays.
  - The sweep removes nothing and reports `skipped` with the reason when a captured step did not report `build-finished` with success (this includes a failing optional `clippy` step), when a reported unit cannot be matched to a hash, when `target/debug/.cargo-lock` is held or missing, or when `ps` shows a `cargo`, `rustc`, `rustdoc` or `clippy-driver` process using that `target/`. It holds `.cargo-lock` while it deletes, so a Cargo command started in the meantime waits.
  - `WarmResult.sweep` carries a `SweepResult` (`status`, `detail`, `entries`, `bytes_freed`), and `warm-base` prints `WARM_SWEEP_STATUS`, `WARM_SWEEP_ENTRIES`, `WARM_SWEEP_BYTES` and `WARM_SWEEP_DETAIL` after `WARM_STATUS`. Bytes are allocated blocks, counted once per inode and only when every hard link to it was removed. Blocks an APFS clone in a worktree still shares are included in the count although the disk gets them back only when that clone goes.
  - `D3NEXUS_WARM_SWEEP=0` turns the sweep off and runs the Cargo steps as before; `D3NEXUS_WARM_SWEEP=dry-run` (also `dry_run`, in any letter case) reports what would be removed and deletes nothing. Any other value, and an unset variable, runs the sweep. The `WARM_SWEEP_*` lines appear only when `WARM_STATUS` is `warmed`.
  - A command narrower than the warm steps that is run in the base checkout (`cargo test -p <crate>`, a build with other `RUSTFLAGS`) builds units the warm steps do not use, and the next warm removes them again.
- **Tests**: `tests/test_rwc_rust_warm_sweep.py` builds fake `target/debug` trees for the hash rule, a fresh unit with an old mtime, hard-linked objects and the byte count, uplifted copies, the compile-window rule, dry run and each refusal, covers the `warm_base` wiring and the CLI lines, and runs one test against the installed Cargo (skipped without it): a clean warm removes nothing, a later warm removes exactly the entries that narrower commands added, and every warm unit is still fresh afterwards. `scripts/verify.sh` runs the file in section 30.

---

## 1.44.1 — 2026-12-09

Fixes the **Persona Bindings** card of the Tasks Dashboard: switching provider no longer carries the previous provider's model, Claude effort lists match what each model accepts (including `max`), and the model and effort lists redraw as soon as a choice is made.

### Fixed

- **Provider switch saved the previous provider's model (`skills/check-tasks/resources/dashboard/tasks_dashboard.html`, `scripts/model_discovery.py`)**:
  - `handlePersonaCliChange` passed the binding to `getPersonaModelsForCli` with its `cli` relabelled to the new provider, so the old model was listed first under the new provider and saved. `update_persona_binding()` then registered it as a new alias in `~/.d3nexus/personas.json`, for example `claude-carbon` pointing at `gemini-4-carbon-medium`. The handler now passes the binding unchanged and defaults to the first model the provider itself reported (`source` other than `catalogue`), so a leftover alias that sorts first is not picked. When the provider reported none (kiro never does; agy before a rescan or quota refresh), it falls back to the first entry. The model, effort and scope handlers merge the pending draft instead of relabelling the binding.
  - Aliases written by this bug before 1.44.1 stay in `~/.d3nexus/personas.json` and in project-scope `<repo>/.agents/config/personas.json` files until removed. Section 4 of `RELEASE_NOTES.md` at tag `v1.44.1` explains how to find them and remove them safely.
- **Claude effort levels (`scripts/model_discovery.py`)**: `_default_claude_efforts()` returns the levels `claude --effort` accepts for each model: `low`, `medium`, `high`, `xhigh` and `max` for Claude 4.7 and later and for the aliases `opus`, `sonnet` and `fable`; no `xhigh` for 4.6 models; `low` to `high` for Opus 4.5; none for earlier Claude 4 models (Haiku 4.5, Sonnet 4.5, Opus 4.1, Opus 4, Sonnet 4). Catalogue Claude entries are merged with these levels, so `claude-opus` and `claude-sonnet` now offer `max`. Picking a level that a catalogue entry lacks adds it to that entry, as before.
- **Claude model names (`scripts/model_discovery.py`)**: `normalize_claude_model_name()` maps `Claude Fable X.Y` to `claude-fable-x-y`, and bare family names from per-model usage limits (`Fable`, `Opus`) to their `claude --model` aliases (`fable`, `opus`).
- **Selector redraw delay (`skills/check-tasks/resources/dashboard/tasks_dashboard.html`)**: after a pick the select kept focus, and `rerenderActiveOrchestrationPanel()` held the redraw back until focus moved and the next 5-second poll ran. Persona selects now release focus on change (`commitPersonaSelect()`), so the dependent model and effort lists redraw at once.
- **Tests**: `tests/test_tdp_model_discovery_and_bindings.py` covers binding a model id that two clis offer (agy's literal `claude-sonnet-4-6`), the Claude effort sets and the new name cases; `tests/test_tasks_dashboard_pool_persona_e2e.py` switches provider with the select focused and with a leftover alias seeded, waits at most 2 s for the effort list to follow the chosen model, and asserts that no agy model is saved under another cli.

---

## 1.44.0 — 2026-12-08

Delivers **Dart Worktree Pool Codegen, Cache Relinking, IDE Clean-Tree Guard & Xcode DerivedData GC Hardening (`dart_worktree_pool_codegen_and_deriveddata_hardening`, `ca5523c5`)** across `scripts/_worktree_storage.py`, `scripts/_bookkeeping_paths.py`, `skills/dev-implementation/resources/scripts/bootstrap_worktree.sh`, `skills/dev-implementation/resources/scripts/manage_worker_pool.py`, `scripts/agy_dispatch.py`, `skills/quality_check/resources/scripts/verify_polyglot_registry.py`, and `scripts/worktree_gc.py`, closing observations `#2109`, `#2220`, `#2229`, `#2230`, `#2333`, and `#2334` (`#2320` companion hardening).

### Added

- **Dart `.dart_tool` atomic path relinking, `+1s` `pub.dart:332` mtime normalization, stale `.dill` scrubbing, polyglot `warm-base`, and `.worktrees/<hub>` bridges (`scripts/_worktree_storage.py`, `bootstrap_worktree.sh`, `#2230`)**:
  - `relink_dart_tool_paths()` removes parent `.dart_tool/flutter_build/` directories and rewrites hardcoded parent checkout paths (`file://<src>` and `<src>`) to `<dst_root_resolved>` across `native_assets.yaml` and UTF-8 `hooks_runner/**` metadata (`< 2 MiB`, skipping binary suffixes, symlinks, and NUL bytes) via atomic same-directory temp-file + `os.replace`, with dual unresolved/resolved negative lookahead so repeated runs on nested `.worktrees/<slot>` paths are strictly idempotent; `seed_build_caches()` also discovers and seeds untracked gitignored subpackage `<pkg>/.dart_tool` directories when root `pubspec.lock` matches.
  - `normalize_dart_pub_mtimes()` stamps clean `pubspec.lock` and all existing `.dart_tool/package_config.json` files to `>= max(mtime(pubspec.yaml)) + 1s` (`1_000_000_000` ns) to prevent implicit `flutter pub get` stalls (`flutter_tools` `pub.dart:332`), and `_cmd_bootstrap_seed` triggers `mirror_source_mtimes()` whenever any `.dart_tool` path is seeded, emits `DART_TOOL_SEEDED=1` only when every `_dart_package_dirs(repo_root)` package with `package_config.json` in `repo_root` is seeded, and skips redundant `melos bootstrap` / `flutter pub get` in `bootstrap_worktree.sh` unless `melos.yaml` declares bootstrap lifecycle hooks (`postbootstrap:` or `bootstrap.hooks`).
  - `scrub_stale_dart_build_artifacts()` deletes superseded root `build/*.cache.dill.track.dill` files and prunes old `.dart_tool/flutter_build/*` hash directories during `warm-base --stack dart`, `maybe_trigger_warm_base()` evaluates both `"rust"` and `"dart"` (`pubspec.yaml` + manifest `capabilities.codegen`) independently while preserving backward-compatible status tokens, and `ensure_worktree_hub_bridges()` (plus shell fallback in `bootstrap_worktree.sh`) auto-creates `.worktrees/<hub> -> ../../<hub>` relative bridge symlinks for tracked `../<hub>/...` symlinks such as `shared-contracts`.
- **2-slot worker pool Dart codegen refresh & multi-wave merge propagation (`scripts/_worktree_storage.py`, `manage_worker_pool.py`, `#2109`, `#2230`)**:
  - `seed_codegen_outputs(..., replace_existing=False)` adds opt-in `replace_existing=True` (used by `manage_worker_pool.link_shared_caches` alongside fresh-mount `relink_dart_tool_paths`, `mirror_source_mtimes`, and `normalize_dart_pub_mtimes`) so stale or deleted gitignored generated files (`*.g.dart`, `*.freezed.dart`, `*.gr.dart`, `*.config.dart`, `*.mocks.dart`, `*.gen.dart`, `**/generated/**`) surviving `git clean -fd` are purged and re-seeded on both `init_slots` and `sync_slot`.
  - `sync_merged_slot_codegen()` (invoked inside `manage_worker_pool.merge_slot`) propagates touched-package generated outputs from `slot_wt` back to `main_wt` after single-slot merges, and on 3-way same-package merge collisions evicts stale package outputs in `main_wt` and executes manifest `capabilities.codegen` (emitting `CODEGEN_MERGE_SYNC=<status>:<rc>` and heartbeat `[codegen_rc=<rc>]` diagnostics on non-zero exit).
- **Orphaned Darwin Xcode `DerivedData` reaper & multi-clone `--prune-cache-dir` reclamation (`scripts/_worktree_storage.py`, `manage_worker_pool.py`, `scripts/worktree_gc.py`, `skills/using-git-worktrees/SKILL.md`, `#2220`)**:
  - `reap_orphaned_xcode_derived_data()` (honoring `D3NEXUS_DERIVED_DATA_GC=0` opt-out and `D3NEXUS_XCODE_DERIVED_DATA_DIR` override) scans `DerivedData/*/info.plist` (`WorkspacePath`) via fault-tolerant `plistlib.load`, removing only entries strictly under `<repo_root>/.worktrees/<deleted_wt>` while preserving active checkouts, bridge symlinks, sibling repositories, and `ModuleCache.noindex`; wired into `manage_worker_pool.cleanup_slots_report` (`derived_data_removed`) and `d3nexus worktree-gc` (`--dry-run` report by default; deletion under `--apply --prune-caches` after `apply_removals`).
  - `d3nexus worktree-gc --prune-cache-dir <name>` validates names against `REGENERABLE_CACHE_NAMES` (exit `2` on invalid/non-regenerable paths) and prunes APFS CoW cache clones across `repo_root` plus `INACTIVE_UNMERGED`, `MERGED_CLEAN`, and clean-tracked `idle` pool slots while enforcing `probe_active_writer_lock()` (also added to `_prune_caches_unlocked`) and reporting `reclaimed_bytes`, `orphaned_derived_data`, and `named_cache_actions`.
- **Headless PTY non-interactive pager & Flutter analytics guards (`scripts/_worktree_storage.py`, `scripts/agy_dispatch.py`, `skills/dev-implementation/references/worker-execution-rules.md`, `#2333`, `#2334`)**:
  - `NON_INTERACTIVE_PAGER_DEFAULTS` (`PAGER=cat`, `GIT_PAGER=cat`, `NEXTEST_PAGER=cat`, `MANPAGER=cat`, `SYSTEMD_PAGER=cat`) and `FLUTTER_SUPPRESS_ANALYTICS=true` are injected when unset/blank across `build_flutter_cache_env()`, `build_toolchain_env()`, and `agy_dispatch.py` (`_isolate_launch_env`, direct/wave subprocesses, and `_run_single_attempt`, honoring `D3NEXUS_PAGER_GUARD=0`), paired with `--no-pager` guidance for headless `cargo nextest list` / `show-config`.
- **Verify suites (`scripts/verify.sh`)**: section 45 (`tests/test_dwpc_dart_storage_and_bootstrap.py`, `tests/test_dwpc_clean_tree_and_headless_env.py`, `tests/test_dwpc_worker_pool_codegen_and_cleanup.py`, `tests/test_dwpc_worktree_gc_and_acceptance.py`), 45 tests covering 16 `DWPC-*` BDD scenarios — 198 active suites total.

### Fixed

- **Path-scoped 8-key `restore_ide_title_noise` & clean-tree `.vscode/settings.json` guards (`scripts/_worktree_storage.py`, `scripts/_bookkeeping_paths.py`, `bootstrap_worktree.sh`, `verify_polyglot_registry.py`, `manage_worker_pool.py`, `#2229`, `#2320`)**:
  - Scopes `restore_ide_title_noise()` to `git status --porcelain -- .vscode/settings.json` (`[" M .vscode/settings.json"]`) and unifies `MANAGED_VSCODE_COLOR_KEYS` across all 8 managed `titleBar.*` / `statusBar.*` color keys in `_worktree_storage.py`, `_bookkeeping_paths.py`, and `verify_polyglot_registry.py`, exposing `_worktree_storage.py restore-ide-title --worktree <path>`.
  - `bootstrap_worktree.sh` skips copying parent `.vscode/settings.json` and skips `resume_context.py --sync-title` when `.vscode/settings.json` is git-tracked in `HEAD` (running `restore-ide-title` before exit as defense-in-depth); `verify_polyglot_registry.py` invokes `restore_ide_title_noise()` before `verify_polyglot_execution` provider steps (`contract_diff`), `mark_gate4_complete_on_receipt`, and `rebind_gate4_receipt_if_code_unchanged`; and `manage_worker_pool.cleanup_slots_report` restores `.vscode/settings.json` noise even alongside untracked `"?? "` files while preserving tracked-dirty slots untouched.

---

## 1.43.0 — 2026-12-08

Adds **Full Auto Mode Skill Pair & Role 2.1 Circuit-Breaker Arbiter (`full_auto_mode_skills`)** across `d3nexus:full-auto-on`, `d3nexus:full-auto-off`, `scripts/full_auto_mode.py`, `bin/d3nexus`, `scripts/resume_context.py`, `sync_task_status.py`, and `lifecycle_runner.py`. Operators can now explicitly arm end-to-end autonomous execution from any active lifecycle stage (Stage 1, Stage 2, or Stage 3) continuously through Gate 5 across single epics or multi-parent stacked epic queues, delegating Soft Circuit Breakers strictly to **Role 2.1 (`ai_architect_reviewer`)** with verbatim JSONL Decision Ledger auditing while keeping disarmed `/dev-lifecycle` behavior 100% unchanged and enforcing a five-code Hard-Halt Safety Floor before Gate 5.

### Added

- **Opt-in Full Auto Mode skill pair (`skills/full-auto-on/SKILL.md`, `skills/full-auto-on/arbiter-and-queue-protocol.md`, `skills/full-auto-off/SKILL.md`)**:
  - `d3nexus:full-auto-on` arms explicit TTL-bounded autonomous execution (`--epics <slug[,slug2,...]>` or `--stage1-bootstrap`, `--for <Nh>`, `--base <branch>`) from Stage 1/2/3 to Gate 5 while keeping all mechanical validators (`check_document.py`, `check_epic_readiness.py`, `run_task_checks.py`, `audit_epic.py`, `check_bdd_traceability.py`, `@quality_check --profile epic`) mandatory and prohibiting autonomous `git merge` onto `<base_branch>` or `git push`.
  - `d3nexus:full-auto-off` immediately disarms `.devtool/state/full_auto_mode.json`, halts any in-flight armed `lifecycle_runner.py` run cleanly at its next boundary (`FULL_AUTO_DISARMED`), and renders recorded `FAD-<NN>` decisions (`d3nexus full-auto render-report`) while preserving completed epics and commit SHAs.
- **Shared-flock state engine, JSONL Decision Ledger, and structural pivot keys (`scripts/full_auto_mode.py`, `bin/d3nexus`)**:
  - `d3nexus full-auto on|bind-epic|off|status|log-decision|bind-sha|complete-epic|render-report` synchronizes both `.devtool/state/full_auto_mode.json` and `.devtool/state/full_auto_decisions.<epic_slug>.jsonl` under a single `fcntl.flock` on `.devtool/state/.full_auto.lock` (monotonic `FAD-01`, `FAD-02`, ... IDs, `decided_by_persona == "ai_architect_reviewer"` enforcement, `2..3` options validation, and atomic temp-file `os.replace` SHA binding).
  - `compute_pivot_key()` normalizes file/symbol/category anchors structurally (`"<rel_path>::<symbol_or_category>"`, stripping `:142`, `:L142-L155`, `#L10-L45`, `(line 142)`, `, line 142`, and `lines 10-20` spans with zero filesystem reads) so line-number shifts across fix rounds cannot evade the `+1` `FIX_LOOP` pivot cap, and `arm_full_auto()` preserves `completed_epics`, `stacked_bases`, `pivot_counts`, and `arbiter_extra_round_used` when re-arming identical unfinished targets to renew TTL.
  - `bind_stage1_epic()` locks Stage 1 bootstrap sessions (`bootstrap_stage1_wildcard: true` -> `false`, `target_epics: [<slug>]`) before `--gate 1 --by full-auto` can be recorded, and `enforce_ttl_or_halt()` executes before `is_full_auto_armed()` to record `TTL_EXPIRED` checkpoints and pending decisions cleanly without resetting `completed_epics`.
- **Autonomous Gate 1–2 validation, heartbeat prefixing, and stacked Gate 4 worktree certification (`scripts/resume_context.py`, `skills/dev-implementation/resources/scripts/sync_task_status.py`)**:
  - `resume_context.py --by full-auto` rejects `--gate 5` (exit `2`), enforces `enforce_ttl_or_halt()`, bound `target_epics` membership, `[FULL-AUTO]` approval rationale, and exact normalized slug-bound Gate 1 spec resolution (rejecting Stage 2 HLD overviews and substring neighbor specs), prefixes `"[FULL-AUTO] "` onto armed `--state` heartbeats, and appends the Role 2.1 Arbiter JSON schema to `--emit-prompt brief --brief-role fix-planner` when armed.
  - `sync_task_status.py check-prereqs --allow-gate4-worktree` certifies unmerged stacked prerequisite epics only when Full Auto Mode is armed and the prerequisite worktree sits on `refs/heads/epic/<prereq>` with a clean non-bookkeeping git tree, all tasks `done`, and `build/quality/gate4_receipt.json` matching `HEAD` (`status == "PASS"`, `profile == "epic"`, `gate4_complete is True`).
- **Role 2.1 Circuit-Breaker Arbiter, `+1` pivot/convergence caps, Hard-Halt Safety Floor, and multi-parent `--epics` queue coordinator (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`)**:
  - Armed `step_principal_review()` and `step_cross_model_review()` evaluate real `run_external_review.py triage` `- **Action**:` directives and open `Critical` rows without disarmed substring false positives, re-verify TTL and armed status across external-review and persona subprocess boundaries, dispatch Role 2.1 (`ai_architect_reviewer`, `--mode read-only`) on Soft Circuit Breakers (`Debatable`, `Not shown`, compliant internal `SHARED_CONTRACT_CONFLICT` workarounds, first-occurrence `FIX_LOOP` root-cause pivots, and one post-Round-3 `MAX_ROUNDS_CRITICAL_REMAINING` convergence pass with durable `.pipeline.json` / ledger resume), append `FAD-<NN>` records, and bind `applied_commit_sha` after Role 2.3 remediation.
  - Enforces the five-code Hard-Halt Safety Floor (`TIER1_CRITICAL_CONFLICT`, `PIVOT_EXHAUSTED_FIX_LOOP`, `TTL_EXPIRED`, `INFRA_QUOTA_OR_MODEL_STOP`, `CYCLIC_OR_BROKEN_DAG`), epic-scoped `BaseException` disarm cleanup, pure read-only `--dry-run` topological previews, remaining-target queue coverage validation, and `lifecycle_runner.py --epics <slug1,slug2,...>` multi-parent integration branch synthesis (`epic/<child>-base`), rendering `## Autonomous Circuit-Breaker Decisions` at Gate 5 (or `## Ready-to-Land Completed Epics` on mid-queue Hard-Halts) and auto-disarming on `gate5_reached`.
- **Governance & review skill alignment (`rules/CRITICAL_RULES.md`, `skills/principal-review/SKILL.md`, `skills/cross-model-review/SKILL.md`)**: documents the narrow opt-in `d3nexus:full-auto-on` Role 2.1 Arbiter exception inside Rule 6 while preserving 100% verbatim `main` wording across Rules 1–5 and Stage 3 `AUTO MODE` within the `8192`-byte (`8189` bytes, `980` words) cap.
- **Verify suites (`scripts/verify.sh`)**: section 44 (`tests/test_fam_state_and_ledger.py`, `tests/test_fam_skill_contracts.py`, `tests/test_fam_lifecycle_hooks.py`, `tests/test_fam_runner_arbiter.py`, `tests/test_fam_end_to_end_acceptance.py`), 93 tests covering 16 `FAM-*` BDD scenarios — 194 active suites total.

---

## 1.42.0 — 2026-12-07

Delivers **Dev-Lifecycle & Task-Observer Remediation (`dev_lifecycle_observer_remediation`)**, **Worker Pool APFS CoW Mtime Mirroring & Incremental `sccache` Guarding (`#2058`, `#2312`, `#2314`)**, **Task Contract, Wrapper & Headless Dispatch Hardening (`#2249`, `#2319`, `#2330`)**, **External Review Live-BDD & Contract Sync Route Precision (`#2317`, `#2318`, `#2320`)**, **Quality Provider Monorepo & Disk Headroom Guards (`#2293`, `#2310`, `#2328`)**, and **Claude Quota Keychain Sync & Tasks Dashboard Epic Hygiene**.

### Added

- **Task-observer CLI, archival hooks, and schema guardrails (`scripts/observation_log_tools.py`, `bin/d3nexus`, `scripts/resume_context.py`, `scripts/verify.sh`)**:
  - `d3nexus obs-search` / `obs-close` and `observation_log_tools.py check` provide keyword search, archival closure into `observation-log/archive/`, and YAML frontmatter/filename schema validation enforced in `scripts/verify.sh` (`sec_10b`).
  - `resume_context.py --complete --close-obs` wires observation closure directly into Stage 4 completion.
- **Dev-lifecycle runner parity, idle-stall watchdogs, canonical state envelopes, and safety guards (`scripts/_state_envelope.py`, `scripts/_process_safety.py`, `scripts/agy_dispatch.py`, `scripts/dev_config.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`)**:
  - Canonicalizes multi-slot pool state envelopes and externalized locks across concurrent slots, unifies Stage 2 and Stage 3 task contract/readiness validators, and routes Stage 4 ledger updates cleanly from linked worktrees.
  - Integrates bounded idle-stall watchdogs across `agy_dispatch.py`, `dev_config.py`, `lifecycle_runner.py`, and `run_external_review.py`, line-buffered real-time `--log` streaming on `dev_config.py dispatch`, `d3nexus lifecycle-runner` / `check-spec-path` portable satellite subcommands, DAG ready-queue slot scheduling, hypervisor/Docker process safety guards, `--check-git-ignore`, `--revoke-gate`, explicit Gate 1 confirmation validation, `*.vi.md` exclusion, and `--ignore-unacked-out-of-scope` scoped RFC checks.
  - External review adds explicit `--profile` pinning (`run_external_review.py` and `dev_config.py review set`), `record-decision`, nested subagent process watchdogs, `Verdict: FAIL` normalization, header-keyed finding deduplication, and anchored `CW-*` contract conflict exemptions.
- **Rust in-source unit-test contract enforcement (`skills/dev-implementation/resources/scripts/check_task_contract.py`, `skills/dev-designer/references/*.md`, `#2249`)**:
  - `check_rust_insource_unit_tests()` inspects touched Rust crates containing `#[cfg(test)]` or `#[test]` under `src/` and flags tasks whose non-RED verification rows only execute `--test <integration_bin>` targets without running the crate's unit-test target (such as `cargo test -p <crate> --lib`).
- **Playwright deterministic worktree port probing (`skills/web-quality-check/resources/scripts/run_playwright_harness.py`, `skills/quality_check/references/gate4-speed-guide.md`, `#2328`)**:
  - `is_port_available()`, `resolve_worktree_port()`, and `--auto-worktree-port` (`{port}` substitution + `PORT` / `D3NEXUS_PLAYWRIGHT_PORT` export) probe `127.0.0.1:<candidate>` for active host listeners before launching `webServer`, advancing to the next free port in `[20000, 30000)` and aborting immediately if `server_proc` exits during healthcheck polling.
- **Low-disk Rust `llvm-cov` cache pruning and Flutter `TMPDIR` test-bundle reaping (`skills/rust-quality-check/resources/scripts/validate_rust_quality.py`, `skills/flutter-quality-check/resources/scripts/validate_flutter_quality.py`, `#2293`, `#2310`)**:
  - `maybe_prune_incremental_cache_for_coverage()` checks free disk headroom (`10 GiB` default, `D3NEXUS_LLVM_COV_MIN_FREE_BYTES` override) and prunes `target/debug/incremental` before `cargo llvm-cov` runs when disk space is low.
  - `reap_orphaned_flutter_test_tmpdir()` safely removes inactive `$TMPDIR/flutter_tools.*` directories containing `flutter_test_*` compiler/listener bundles with zero open `lsof` descriptors before and after Flutter test runs while leaving live dev servers untouched.
- **Verify suites (`scripts/verify.sh`)**: sections 42 (`test_phase1a_review_and_streaming.py`, `test_phase1b_pool_and_envelopes.py`, `test_phase2a_validator_parity.py`, `test_phase2b_cli_and_stage4.py`, `test_phase3_watchdog_se12_and_c7.py`) and 43 (`test_v142_pool_and_rust_cache.py`, `test_v142_task_contract_and_dispatch.py`, `test_v142_review_contracts_and_title.py`, `test_v142_quality_providers.py`) — 189 total suites.

### Changed

- **Opt-in `sccache` under incremental Cargo builds (`scripts/_worktree_storage.py`, `#2314`)**: `build_rust_cache_env()` no longer auto-injects `RUSTC_WRAPPER=sccache` by default when Cargo incremental compilation is active (`CARGO_INCREMENTAL` unset or `!= "0"`), avoiding uncacheable `-C incremental` wrapper overhead alongside APFS CoW `target/` trees. Setting `D3NEXUS_SCCACHE=1` (or `CARGO_INCREMENTAL=0`) enables `sccache`, pairs `D3NEXUS_SCCACHE=1` with `CARGO_INCREMENTAL=0`, and populates `SCCACHE_BASEDIRS` from the shared repository/worktree parent directory.

### Fixed

- **Worker-pool slot CoW source mtime mirroring & duplicate test-binary pruning (`skills/dev-implementation/resources/scripts/manage_worker_pool.py`, `scripts/_worktree_storage.py`, `#2312`)**: `link_shared_caches()` (used by `init_slots` and `sync_slot`) now calls `mirror_source_mtimes(main_wt, slot_wt)` whenever `cow_copy` mounts are materialized and prunes superseded multi-hash executable test binaries in `target/debug/deps` (with `.fingerprint` Cargo unit disambiguation).
- **Outbound `symlink` leaf validation in pooled slots (`skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`, `#2058`)**: `_load_pool_mounts_with_errors()` passes `allow_symlink_leaf=(raw_mode == "symlink")` so `PoolWorkspaceStrategy.from_repo(slot_wt)` validates outbound slot symlinks without false traversal errors while keeping `cow_copy` and `..` traversal fail-closed.
- **Non-chdir `uv --project` path resolution (`_stack_lifecycle_registry.py`, `check_task_contract.py`, `#2330`)**: `_extract_monorepo_dir_wrapper()` distinguishes non-chdir `uv --project` from chdir `uv --directory` (`-C`, `npm --prefix`) and `_resolve_target_with_wrapper_dir()` normalizes `..` segments via `posixpath.normpath`.
- **Device/live `Downstream Callers` catch-22 & headless `zsh -ic` `stdin` isolation (`check_task_contract.py`, `task_contract.py`, `scripts/agy_dispatch.py`, `scripts/dev_config.py`, `#2319`)**: exempts `integration_test/` and HLD `live`/`needs:` paths in `Downstream Callers`, allows declared `Needs:` rows recorded `BLOCKED ("unset: <VAR>")` to defer in `evaluate_done_gate()` condition 3 when host test rows pass, and passes `stdin=subprocess.DEVNULL` (plus `start_new_session=True` on `zsh -ic` preflight/wave children) so backgrounded PTY dispatches never stall on `SIGTTIN`.
- **Rust `.rs` and Cargo `--test` filtering on skipped live BDD suites (`skills/dev-implementation/resources/scripts/run_external_review.py`, `#2318`)**: `collect_facts()` includes `.rs` files and named Cargo `--test <stem>` / `--test=<stem>` targets when excluding BDD scenario IDs covered solely by skipped `Integration results (live, needs: ...)` commands.
- **Same-file parameterized route matching & satellite `--domain` auto-detection (`skills/sync-shared-contracts/resources/scripts/sync_contracts.py`, `#2317`)**: `scan_target_codebase()` matches ordered route segments and 2-tier HTTP verb compatibility within the same file instead of a repo-wide substring set, and `resolve_default_domain()` auto-detects the domain from `.agents/contract_map.json`, `.agents/contract_sync.json`, or the satellite `shared-contracts` symlink target across `brief`, `check`, and `ack`.
- **Secondary worktree tracked `.vscode/settings.json` cleanliness (`scripts/resume_context.py`, `sync_contracts.py`, `verify_polyglot_registry.py`, `run_external_review.py`, `#2320`)**: `sync_window_title()` skips mutating git-tracked `.vscode/settings.json` inside secondary git worktrees (`.git` file), and clean-tree gates tolerate benign `window.title` / status-bar color metadata diffs while failing closed on substantive settings edits.
- **Monorepo `ui_review` empty-subproject short-circuit (`skills/web-quality-check/resources/scripts/audit_ui_state_and_styles.py`, `#2328`)**: short-circuits with `NOT_APPLICABLE` (`scope_unmodified`) when the repository has diverged or modified files relative to `--base-ref` and zero UI files changed inside `--project-root`.
- **Claude quota Keychain sync & Tasks dashboard epic hygiene (`scripts/agy_quota.py`, `skills/check-tasks/resources/scripts/check_tasks.py`)**: syncs read-only profile keychain Claude OAuth tokens to the host login keychain, persists `Pending` and `Cancel` states for worktree-only and branch-only epics, and filters completed/orphan state files out of active Section II execution.

---

## 1.41.0 — 2026-12-04

Adds **External Review Provider and Profile Exhaustion (`review_provider_profile_exhaustion`)** across `principal-review`, `cross-model-review`, `agy_profile_pool.py`, and `lifecycle_runner.py`. Principal Review and Cross-Model Review now walk candidates as two nested loops — outer over configured review providers, inner over each provider's eligible profiles — leasing `agy` profiles in descending remaining-headroom order (`max_headroom`), checking per-model entitlement and bucket quotas (`argonWeekly`, `gemini5h`, `claude5h`), isolating `claude5h` cooldowns without blocking `gemini5h` or `argonWeekly`, persisting rounds only on valid verdicts with `- **Profile**:` metadata, and exiting with distinct code `3` when every candidate pair is spent.

### Added

- **Model-bucket matching, headroom ordering, and bucket-isolated cooldown (`scripts/agy_profile_pool.py`)**:
  - `agy_quota_pool_for_model(model_id)` maps `agy` models to their consumed quota pool (`claude5h` for third-party Claude/GPT models, `argonWeekly` for Argon / `orchestrator`+`g1-pro`, `gemini5h` for Hydrogen/Carbon/Neon).
  - `agy_profile_offers_model(payload, model_id)` filters out unentitled profiles (`hasArgon == False`, `unavailable == True`, or absent from non-empty `availableModels`) without marking them exhausted.
  - `acquire(..., exclude_profiles=(), required_model=None, selection_strategy="max_headroom")` ranks passing `agy` candidates by `(-target_bucket_fraction, pool_order_index)` while keeping default `"pool_order"` EDF selection unchanged for persona subagent `dispatch`.
  - `mark_exhausted(..., quota_pool="claude5h")` and `_finalize_claim(..., quota_pool="claude5h")` record bucket-scoped cooldowns in `bucket_exhausted["claude5h"]` and invalidate cached `claude5h` fractions within the 120s cache TTL without setting top-level `exhausted_until` or obstructing `gemini5h` / `argonWeekly` callers.
- **Nested `(provider, profile)` exhaustion, leased `ag_run` launch, and grounded classification (`skills/dev-implementation/resources/scripts/run_external_review.py`)**:
  - Shared coordinator `_run_with_candidate_exhaustion()` runs mechanical pre-checks once and walks `(provider, profile)` pairs across epic `--kind code`, epic `--kind principal`, `--doc` principal, and ad-hoc branch reviews; `--auto-quota` walks all configured providers while explicit `--cli` / sticky single-provider mode walks that provider's profiles.
  - Rejects incompatible `--auto-quota --model` and `--auto-quota --cli` flag combinations upfront with exit `2`, and expands catalogue model aliases (`argon`, `orchestrator-argon`, `codex-gpt`) when paired with `--cli <provider> --model <alias>`.
  - Launches non-host leased `agy` profiles via `zsh -ic 'ag_run "$0" cli "$@"'` with `REAL_HOME` in the child environment, `--sandbox --mode plan`, daemon lease heartbeats, `SIGTERM` process-group forwarding, and `finally:` lease release.
  - `classify_review_attempt()` enforces 5-step precedence (`tree_modified` -> `timeout` -> valid `verdict` -> `unparseable_verdict` -> `profile_unusable` vs `bad_review`) and gates `stdout` error matching on non-zero exit, zero verdict/findings, `<= 8` non-empty lines, and `<= 1024` UTF-8 bytes so quoted `"429"` or `"RESOURCE_EXHAUSTED"` prose inside reviews never triggers rotation.
  - Persists rounds to `principal_review.md` / `review_results.md` only on valid verdicts with `- **CLI**:` and `- **Profile**:` metadata (`• Profile:` in triage headers), logs failed attempts exclusively under `build/reviews/`, computes `delta_round_context()` round numbers from `len(completed) + 1`, and exits `3` (`EXIT_CANDIDATES_EXHAUSTED`) with per-pair `stderr` diagnostics when every candidate pair is spent.
- **Autonomous lifecycle runner exit `3` / exit `2` halt handling (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`)**:
  - `_handle_review_run_failure()` guards both `step_principal_review()` and `step_cross_model_review()` before `triage`, rolling back the incremented round counter and halting cleanly with `REVIEW_PROVIDERS_EXHAUSTED` (`quota_low` / `quota` or `model_unavailable` / `blocker`) on exit `3` and `REVIEW_EXECUTION_FAILED` on exit `2`.
- **Verify suites (`scripts/verify.sh`)**: section 41 (`tests/test_rpe_pool_headroom_and_buckets.py`, `tests/test_rpe_review_exhaustion.py`, `tests/test_rpe_lifecycle_and_docs.py`), 54 hermetic unit, integration, and governance contract tests.

### Changed

- **Review, configuration, and lifecycle skills (`skills/principal-review/SKILL.md`, `skills/cross-model-review/SKILL.md`, `skills/dev-config/SKILL.md`, `skills/dev-lifecycle/SKILL.md`, `skills/dev-implementation/SKILL.md`, `skills/dev-lifecycle/references/*.md`)**: document nested `(provider, profile)` exhaustion, `max_headroom` pool selection, `claude5h` bucket isolation, verdict-only round persistence, single-provider `--model` scoping, and exit `3` halts while preserving persona subagent fail-fast `model_unavailable` rules.

### Fixed

- **Null-safe quota window evaluation & hermetic `IDLE` quota checks (`scripts/agy_profile_pool.py`, `skills/dev-implementation/resources/scripts/run_external_review.py`)**: `_safe_window_info()` and `evaluate_provider_quota()` safely handle missing weekly windows or `{"fraction": None}` without raising `TypeError`, accept `status == "IDLE"` on unused `claude` / `codex` 5-hour windows, and skip host Keychain / live API queries when `REAL_HOME` has no local CLI state.

---

## 1.40.0 — 2026-12-04

Adds **Tasks UI Epic Execution Timing (`tasks_epic_execution_timing`)** to `check-tasks`. Every epic card in Section II (**Worktree & Profile (PIC) Execution**) of the Task Dashboard now displays full-lifecycle `Start`, `End` (`Running` while executing in Doing, or frozen local timestamp when paused, cancelled, or completed), and `Duration` directly to the right of the `PIC` badge, backed by timezone-aware UTC resolution in `check_tasks.py` and a 1-minute client-side live duration ticker that preserves Tier 2 DOM and scroll stability.

### Added

- **Full-lifecycle epic timing harvester (`skills/check-tasks/resources/scripts/check_tasks.py`)**:
  - `compute_epic_timing()` resolves deterministic UTC `started_at`, `ended_at`, and `duration_seconds` across JSONL event streams (`step_events[].ts`), heartbeats (`updated_at`), Gate 1+ ledger entries, and Spec/Epic document creation timestamps (`_file_creation_utc()`), attaching those fields onto every entry in `epics_summary.epics` as well as `RepoMetadata.active_epic_timing` (covering Stage 1 epics prior to `.devtool/epic/<slug>/` creation).
  - `_parse_strict_tz_datetime()` requires explicit timezone offsets (`Z` or `±HH:MM`) on raw ledger, heartbeat, and execution-state timestamps while excluding naive local `activity_*.log` entries, clamps negative clock skew (`ended_at < started_at`) to `0` seconds, and skips archived `.jsonl` stream reads for historical `done` epics during 5-second `/api/tasks` polls.
  - `scan_repo(repo_path, *, now_utc=None)` forwards an optional reference UTC clock into `_scan_repo_impl` for deterministic testing.
- **Inline timing strip and 1-minute live ticker (`skills/check-tasks/resources/dashboard/tasks_dashboard.html`)**:
  - Renders `[data-epic-timing="<slug>"]` immediately to the right of the `👤 PIC` badge on Row 1 of every `.epic-execution-item` card (`Start: HH:mm DD/MM · End: Running · ⏱ <duration>` in Doing; frozen local `End: HH:mm DD/MM` in Pending/Cancelled/Done; safe `—` placeholders on missing/unparseable timestamps), with full local `YYYY-MM-DD HH:mm:ss` hover tooltips.
  - Registers `setInterval(updateLiveEpicDurations, 60000)` in `initDashboard()` (and syncs on `/api/tasks` polls) to update `[data-epic-live-duration]` `.textContent` every 1 minute in place while `buildTier2Sig(repo)` tracks `started_at` and `ended_at` boundaries without rebuilding Tier 2 `innerHTML` on volatile `duration_seconds` ticks.
  - `updateEpicExecutionState()` optimistically freezes or clears `ended_at` and `execution_state_updated_at` across Pending, Cancel, and Resume clicks and restores both on server error rollback.
- **Verify suites (`scripts/verify.sh`)**: section 40 (`tests/test_teet_harvester_timing.py`, `tests/test_teet_dashboard_timing_ui.py`, `tests/test_teet_e2e_acceptance.py`), 48 tests covering 13 `TEET-*` BDD scenarios across Harvester, Node VM DOM, and Headless Chrome CDP.

### Fixed

- **Spec filename collision guard (`skills/check-tasks/resources/scripts/check_tasks.py`)**: `compute_epic_timing()` matches `docs/superpowers/specs/` files with an anchored `re.fullmatch(rf"(?:\d{4}-\d{2}-\d{2}-)?{re.escape(v)}-design(?:\.[a-z]{2})?\.md", ...)` pattern so shorter epic slugs (such as `auth`) never inherit older timestamps from unrelated specs (`oauth-refresh-design.md`).

---

## 1.39.0 — 2026-12-04

Adds **Parallel Wave Dispatch (`parallel_dispatch`)** and **Host Tuning (`host_tuning`)**. The workers of a wave now start together through `dev_config.py dispatch-wave`, sibling pool slots take turns on shared test state, and the kit records how long heavy work waited. A review of the recorded waits on a 14-core, 64 GB workstation found the time lost to local limits small next to the time workers spend waiting for the model, so the release changes concurrency and telemetry and leaves the limits alone: two host heavy slots, `D3NEXUS_HOST_LOAD_MAX` 1.0 and two pool slots stay as they were. Read the Upgrade notes before running parallel waves in a repository whose tests share state.

### Added

- **`dev_config.py dispatch-wave` (`scripts/dev_config.py`, `skills/dev-config/SKILL.md`)**:
  - Runs the workers of one wave at the same time, one `dispatch` child per job: `dev_config.py [--project-root R] dispatch-wave --persona P [--mode M] --jobs-file F [--epic E] [--wave K] [--role R] [--wait]`. The jobs file is a JSON array of `{slot, task, prompt_file, cwd, log}`; each child resolves the persona from its own `cwd`.
  - Prints one JSON document with `concurrency` and a `results` entry per slot. Exit code `0` means every job finished, `2` means a child stopped on a quota, `1` anything else.
  - A persona that resolves to `agy` with an empty pool runs its jobs one after another.
  - A termination signal sent to `dispatch-wave` is forwarded to its children.
  - Step 1 of `skills/dev-implementation/SKILL.md`, rule 5 of the `scripts/resume_context.py --emit-prompt implement` text and `skills/dev-lifecycle/references/handoff-template.md` now name it as the way to start a wave.
- **Repository test-state lock (`skills/dev-implementation/resources/scripts/run_task_checks.py`)**:
  - In a pool slot, the `RED`, `GREEN`, `REGRESSION` and `TIER-C` rows of `run_task_checks.py` run one at a time per repository, because slot worktrees isolate checkout, venv and caches but not a test database, a fixed port or a temp path. The lock is `test-state-<key>.lock` in the heavy-slot lock directory, shared by every worktree of the repository, taken before the host heavy slot and never waited for while holding one. `TIER-B` and `MEASURE` rows and the quality runner are not affected.
  - `"test_state_isolation": "slot"` in `.agents/quality/check_quality.json` opts a project out; `D3NEXUS_TEST_STATE_LOCK=0` turns the lock off and `=1` forces it. Under `VERIFY_SH_ACTIVE=1` or pytest it is off unless `D3NEXUS_LOCK_DIR` or `D3NEXUS_TEST_STATE_LOCK` is set. The key is added to `check-quality.schema.json` and accepted by `validate_quality_contract.py`.
- **Wait telemetry (`skills/quality_check/resources/scripts/_host_heavy_semaphore.py`, `verify_polyglot_registry.py`, `validate_web_quality.py`, `run_task_checks.py`)**:
  - A capability that took a host heavy slot records `slot_wait_seconds` (until the slot was held) and `host_load_wait_seconds` (inside the load gate) on its check in the provider result and on its step in `.devtool/state/quality_active.json`. `run_task_checks.py` records `slot_wait_seconds` and `test_state_wait_seconds` on each row in `runs.<red|verify|measure>.rows[]` of the task evidence JSON.
  - Both provider-result fields are optional in `provider-result.schema.json` and none of them enters a verdict, hash or fingerprint.
- **`scripts/host_tuning.py`**:
  - `report [--root R] [--json]` prints the host's cores and memory pressure, then from the recorded runs the share of each capability's time spent waiting on heavy slots and host load, the waits per task row and how much of an epic's wall time had two workers running. Under 2% is labelled not a bottleneck, 10% or more a candidate for tuning.
  - `bench --values A,B,C [--runs N] [--env VAR] [--max-load L] [--settle-seconds S] [--timeout T] -- CMD` times one command per value, alternating the values run by run and starting each run only when the 1-minute load is at most 0.4 times the core count, and flags a run that started on a busy host as noisy. `{value}` in the command, or `--env VAR`, is replaced by the value.
  - `skills/quality_check/references/gate4-speed-guide.md` gains the section "Tuning a new host".
- **Verify suites (`scripts/verify.sh`)**: sections 37 (`tests/test_pwd_dispatch_wave.py`), 38 (`tests/test_tsl_test_state_lock.py`, `tests/test_hwt_wait_telemetry.py`) and 39 (`tests/test_htr_host_tuning.py`), 121 tests in all.

### Changed

- **Shared test state in pool slots (`skills/dev-implementation/references/worker-execution-rules.md`)**: the new section "Shared Test State in Pool Slots" tells a worker that a test run it types by hand is not covered by the lock and that it must key shared state on `D3NEXUS_SLOT` or `D3NEXUS_WORKTREE_ID`.

### Fixed

- **Workers left running after SIGTERM (`scripts/agy_dispatch.py`)**: a worker started by `dispatch`, pooled or direct, is now stopped together with its process group when `dispatch` receives SIGTERM, and `dispatch` exits with 128 plus the signal number.
- **Dart test attribution (`skills/quality_check/resources/scripts/result_reports.py`)**: the Dart JSON reporter parser prefers `root_url` over `url`, so a `testWidgets` case is attributed to its suite file instead of `widget_tester.dart` from `flutter_test`.

### Upgrade notes

- **Parallel waves now serialise test rows per repository.** In a repository whose tests share a database, port or temp path, the test rows of two slots no longer overlap, so a wave of two can take longer than before and the second row prints `run_task_checks: waiting for the repository test-state lock`. A project whose fixtures already key on `D3NEXUS_SLOT` or `D3NEXUS_WORKTREE_ID` should set `"test_state_isolation": "slot"`.
- **Repository-local manifest key whitelists must accept `test_state_isolation`** before a manifest declares it.
- **Tools that read provider results strictly** must allow the optional `slot_wait_seconds` and `host_load_wait_seconds` fields.
- **No consumer repository is changed by this release.** Worker counts for a repository belong in that repository's manifest and are measured with `host_tuning.py bench`.

### Known limitations

- **`dispatch-wave` was run for real only with two `claude` workers on trivial tasks** in a throwaway repository. It has not run a full epic wave with `sync`, `finalize-slot` and review, and not against `agy`. Ctrl-C on a real run is untested, and a `dispatch` child killed with SIGKILL can still orphan its worker.
- **The test-state lock covers rows run by `run_task_checks.py`.** A test command a worker types by hand is not locked.
- **Deferred until after Web V1.0**: refilling a freed slot while the rest of the wave runs (rolling refill), `--pool-size 3`, the pool counter and heartbeat fix, and the rest of the wait telemetry (queue time in the dispatch ledger, concurrency in `token_report.py`).
- **`host_tuning.py report` has nothing to say** until a few Gate 4 runs and one epic wave have been recorded on that machine. A worker count found by `bench` holds for that host and that suite only.
- **Two kit acceptance tests start a full `verify.sh`** (`tests/test_token_throttling_acceptance.py`, `tests/test_ohk_docs_and_acceptance.py`): do not run them by hand on a busy host.

---

## 1.38.0 — 2026-12-02

Adds **Gate 4 Throughput (`gate4_throughput`)**, the **Gate 4 host load gate (`gate4_host_contention`)** and **Lifecycle Token Economy (`lifecycle_token_economy`)**. On the kit, Gate 4 (profile `epic`) fell from about 700 s to 118-138 s, and the first call of a headless Claude worker fell from about 48.4K to about 29.0K tokens of context. Gate 4 can now return `BLOCKED` with blocker code `host_busy`; read the Upgrade notes before updating a project that runs it.

### Added

- **Gate 4 fail-fast and per-capability web steps (`skills/quality_check/resources/scripts/verify_polyglot_registry.py`, `skills/web-quality-check/resources/scripts/validate_web_quality.py`)**:
  - In profiles `pr` and `epic`, once a capability has failed, the next heavy capability and every later one of that provider are recorded `BLOCKED` with blocker code `skipped_after_failure`, and the provider verdict stays `FAIL`. `--no-fail-fast` runs them all; profiles `scheduled` and `release` always do.
  - The web provider reports each web capability as its own step instead of one `web` step, and follows the same rule.
- **Capability cache (`skills/quality_check/resources/scripts/_capability_cache.py`, the six `*-quality.schema.json` files)**:
  - Adds the optional top-level manifest key `capability_cache` (`closure`, optional `artifacts` and `key_commands`). An unchanged tracked closure reuses an earlier PASS and reports `cache_hit: reused PASS from <sha>`; records live under `<git common dir>/d3nexus/quality-cache/` and are shared by every worktree; profiles `scheduled` and `release` never read them.
  - The cache is opt-in: no repository declares it yet, the kit included.
- **`verify.sh` flags (`scripts/verify.sh`, `.agents/quality/python-quality.json`)**:
  - `--static-only` runs the static sections only; `--suites-only [--full] [--quiet]` runs the suite scheduler only. The kit manifest runs `test` as `--suites-only --full --quiet` and `architecture` as `--static-only --quiet`, so every suite runs once per Gate 4.
- **Gate 4 Speed Guide (`skills/quality_check/references/gate4-speed-guide.md`)**:
  - Gives measured or configuration-based recommendations for `D3Nexus`, `lyrics-sync`, `nexus`, `android_digital_wallet` and `ios_digital_wallet`, and documents `heavy_capabilities` and `capability_cache`. No consumer repository is changed by this release.
- **Host load gate (`skills/quality_check/resources/scripts/_host_heavy_semaphore.py`, `verify_polyglot_registry.py`, `validate_web_quality.py`)**:
  - Before the first heavy capability of a run starts, and after it holds its host heavy slot, the runner samples the 1-minute load divided by the CPU count and, on macOS, the memory pressure level, every 5 s. While the host is busy it waits and prints heartbeat lines ending in `[waiting for host load]`.
  - When the wait budget is used up, Gate 4 returns `BLOCKED` with blocker code `host_busy`. This means the candidate was not evaluated: run the gate again later and never start a fix round for it.
  - The host is checked once per runner process. After it has been found idle, later heavy capabilities of the run start without another check, because their load is the run's own.
  - Settings: `D3NEXUS_HOST_LOAD_MAX` (default `1.0`, highest allowed load ratio; `0` turns the load signal off), `D3NEXUS_HOST_MEMORY_GATE` (default `2`; `0` off, `2` warning or above, `4` critical only) and `D3NEXUS_HOST_LOAD_WAIT` (default `600` seconds, one budget per runner process). Turning the gate off completely needs both `D3NEXUS_HOST_LOAD_MAX=0` and `D3NEXUS_HOST_MEMORY_GATE=0`.
  - The gate is off under `VERIFY_SH_ACTIVE=1` and pytest unless `D3NEXUS_HOST_LOAD_MAX` or `D3NEXUS_HOST_MEMORY_GATE` is set explicitly, and a process that runs inside a held heavy slot never applies it.
  - Measured on the kit on a settled host: median Gate 4 time 116.1 s with the gate against 116.3 s without it (3 runs each). On a busy host the run ends with `host_busy` in about 1 s.
- **Worktree tokens (`scripts/_worktree_storage.py`, `scripts/agy_dispatch.py`, `skills/dev-implementation/resources/scripts/run_task_checks.py`)**:
  - Child processes of the quality runner, of `run_task_checks.py` and of a kit dispatch get `D3NEXUS_WORKTREE_ID` (8 hex characters, unique per working tree on the host) and, inside a pool slot worktree only, `D3NEXUS_SLOT` (the slot number). Both are recomputed from the working tree; an inherited value is replaced. A project's fixtures can key shared test state (database suffix, port offset, temp directory) on them; nothing in the kit does this for a project.
- **`VERIFY_SH_WORKERS` (`scripts/verify.sh`)**:
  - Sets the number of suite workers of the kit's own `verify.sh` in place of the CPU count; an invalid value is ignored.
- **Worker rule "Waiting on Background Commands" (`skills/dev-implementation/references/worker-execution-rules.md`)**:
  - A worker that backgrounds a long command waits for the process to exit, reads the exit code and then the log; it never waits on a pattern over the log text alone.
- **Token report and dispatch ledger (`scripts/token_report.py`, `bin/d3nexus`, `scripts/agy_dispatch.py`, `scripts/_state_envelope.py`)**:
  - `d3nexus token-report --epic <slug>` writes `.devtool/epic/<slug>/token_report.json` with calls, cached and uncached input, and mean and peak context by role and persona. Every pool dispatch that names an epic appends a line to `.devtool/logs/dispatch_<slug>.jsonl`. Usage is in section 9 of `skills/dev-lifecycle/references/governance-checklists.md`.
- **Headless flags (`scripts/personas.default.json`, `scripts/persona_config.py`, `scripts/measure_headless_baseline.py`, `hooks/session-start`)**:
  - The new `headless_flags` key appends `--strict-mcp-config --tools Bash,Read,Edit,Write,Glob,Grep,Skill` to headless Claude commands, and direct dispatch sets `D3NEXUS_HEADLESS=1` so the session-start hook stays silent. `scripts/measure_headless_baseline.py --out <file>` re-measures the first-call context on a host.

### Changed

- **Gate order (`rules/CRITICAL_RULES.md`, `skills/dev-lifecycle/`, `skills/dev-implementation/`, `skills/cross-model-review/`, `skills/quality_check/`, `docs/lifecycles.en.md`, `lifecycle_runner.py`)**:
  - The Pre-Review Gate (`audit_epic.py`, BDD traceability and `quality_check` profile `pr`) runs before `/cross-model-review`. Gate 4 (profile `epic`) runs once on the converged SHA and is recorded then.
  - A passing `pr` run writes `build/quality/gate4_receipt.json` with `profile: "pr"`; only an `epic` receipt can be marked `gate4_complete` (`--mark-gate4-complete` returns `receipt_profile_not_epic` otherwise).
  - At round 1, `run_external_review.py run --kind code` refuses a SHA that has no passing `pr` or `epic` receipt in a repository with `.agents/quality/check_quality.json`; `--no-receipt-check` bypasses it.
  - `lifecycle_runner.py` runs the Pre-Review Gate as `run_gate4(profile="pr")` and stops with `last_error` when a review run exits non-zero without recording a round.
- **`FIX_LOOP` circuit breaker (`skills/dev-implementation/resources/scripts/run_external_review.py`)**:
  - Halts only on a repeat tagged `[INCOMPLETE_FIX]` or `[NEW_REGRESSION]` at a path fixed in the previous round, and prints the counted findings, instead of matching on file path alone.
- **Compact `resume_context.py` (`scripts/resume_context.py`)**:
  - The default output is the compact summary, at most 4096 bytes; `--full` prints the previous complete harvest and cannot be combined with `--compact`. The state-writing modes (`--state`, `--gate`, `--checkpoint`, `--pending-decision`, `--clear-decision`) print one line.
- **Skill mass reduction (`skills/task-observer/`, `skills/subagent-driven-development/`)**:
  - `task-observer/SKILL.md` goes from 31,799 to 5,295 bytes and `subagent-driven-development/SKILL.md` from 38,538 to 19,663 bytes. Each keeps a stub and a link per section; the moved text is in each skill's `references/`.
- **Epic HLD status checks (`skills/check-tasks/resources/scripts/check_tasks.py`, `skills/dev-implementation/resources/scripts/check_epic_readiness.py`, `skills/dev-designer/`)**:
  - `extract_epic_hld_status` no longer reads `principal_review.md`, `cross_model_review.md` or `bdd_scenarios.md` and accepts the status `proposed`. `check_epic_readiness.py` rule R7 fails an HLD without a handoff whose `Status` does not start with a valid token (`Draft`, `Design`, `Proposed`, `Planning`, `Planned`, `Queued`, `Todo`, `Backlog`, `Ready`, `Inception`, `Unstarted`, `In Progress`, `Done` or `Completed`); `dev-designer` documents the tokens.

### Fixed

- **Quality-run telemetry (`scripts/_state_envelope.py`)**:
  - Under pytest or `VERIFY_SH_ACTIVE=1`, nothing is written to the `.devtool` of the kit's own checkout family, so fixture runs no longer reach live telemetry. Finished runs older than 14 days (`QUALITY_RUN_RETENTION_DAYS`) are dropped on every write of `quality_active.json`.
- **Gate 4 receipts that are not valid UTF-8 (`skills/quality_check/resources/scripts/verify_polyglot_registry.py`, `run_external_review.py`)**:
  - An undecodable `gate4_receipt.json` is treated as corrupt when marking or rebinding and as no receipt by the review check, instead of raising.

### Upgrade notes

- **`host_busy` is a retry, not a failure.** Gate 4 can now return `BLOCKED` with blocker code `host_busy` on an overloaded host. The candidate was not evaluated: run the gate again later and never start a fix round for it. The quality-check skill and the lifecycle governance checklists now say so; the lifecycle runner does not classify it yet (see Known limitations).
- **Set the host gate variables on the command that runs the gate**, not with `export` in a shell profile.
- **Repository-local manifest key whitelists must accept `capability_cache`** before a manifest declares it. See `skills/quality_check/references/gate4-speed-guide.md`.
- **Tools that parse `resume_context.py` output** must pass `--full` to get the previous output.
- **Headless Claude workers** now start with `--strict-mcp-config` and `--tools Bash,Read,Edit,Write,Glob,Grep,Skill`: they use only those built-in tools and load no MCP servers from settings. To restore the previous command, set `"headless_flags": {"claude": []}` in `.agents/config/personas.json` (project) or `~/.d3nexus/personas.json` (user).
- **Epics still in Stage 2** need a `Status` line that starts with one of the tokens listed under Changed before `check_epic_readiness.py` passes.

### Known limitations

- **`host_busy` is routed by instruction only.** `skills/quality_check/SKILL.md`, the governance checklists and the Gate 4 reference of `dev-implementation` tell agents to wait and run the gate again and never to start a fix round. The lifecycle runner's own triage (`lifecycle_runner.py`) does not classify `host_busy` yet; that is an input of the follow-up runner-first AUTO MODE epic.
- **The load gate is on by default and was measured only on the kit.** A repository whose single Gate 4 run takes longer than the 600 s wait budget can return `BLOCKED` to a second, overlapping session.
- **Back-to-back runs wait.** A Gate 4 run started within about a minute of another heavy run on the same host waits for the 1-minute load to fall, typically 30 to 60 s.
- **The gate checks only before the first heavy capability.** It does not protect a capability that is already running, and load that another session adds later is not detected.
- **`capability_cache` is enabled in no repository yet.** The new gate order (`pr` before review, `epic` after convergence) had not been run on a real epic when this release was prepared.
- **Default heavy capabilities.** Without a `heavy_capabilities` list, the heavy set is `test`, `test_unit`, `test_e2e`, `coverage`, `diff_coverage`, `acceptance`, `wasm` and `ffi`. A declared `heavy_capabilities` list replaces that set, so it must name every heavy capability.
- **Token economy: goal G1 is not measured.** The goal of cutting cache-read tokens by at least 50% is not measured in this release. The runner-first AUTO MODE moved to a follow-up epic, and `lifecycle_token_economy` leaves `lifecycle_runner.py`, `rules/CRITICAL_RULES.md` and the lifecycle skills unchanged. The 29.0K figure is the first call of a headless worker, not the cost of an epic.
- **One kit test is load-sensitive.** `tests/test_tasks_dashboard_pool_persona_e2e.py` failed in four of four full `verify.sh` runs with `VERIFY_SH_WORKERS=6`, and alone in two of eight runs at a 1-minute load of 8 to 13. A `verify.sh` run on a loaded host can fail on it.

## 1.37.0 — 2026-11-30

Delivers **APFS Worktree Storage Optimization (`apfs_worktree_storage_optimization`)**, **Cross-Stack Rust/Flutter/Python Build Cache & Mtime Mirroring**, **Receipt-Backed Gate 4 Fast-Path & Host Heavy-Capability Semaphore (`gate4_fast_path_and_host_semaphore`)**, **Tasks Dashboard Pool Management, Quota Sync & Chosen-Profile Persona Selector (`tasks_dashboard_pool_quota_persona`)**, and **Dispatch & Observer Anchoring Hardening**.

### Added

- **APFS Worktree Storage Engine & Garbage Collection (`scripts/_worktree_storage.py`, `scripts/_isolation_site/sitecustomize.py`, `scripts/worktree_gc.py`, `bin/d3nexus`)**:
  - Implements APFS copy-on-write (`cp -c -R`) worktree seeding (`bootstrap-seed`), writer locks, disk-space guardrails, import-isolated `sitecustomize.py` subprocess execution (`exec`), `pool_mounts` optional parity (`cow_copy` / `symlink`), and `d3nexus worktree-gc` with bridge-symlink protection (`tests/test_awso_*.py`, Section 29 in `scripts/verify.sh`).
- **Rust, Flutter & Python Build Cache Optimization (`scripts/_worktree_storage.py`, `run_task_checks.py`, `verify_polyglot_registry.py`, `bootstrap_worktree.sh`, `scripts/agy_dispatch.py`)**:
  - Mirrors base-checkout mtimes onto content-identical worktree files after seeding `target/`, adds `warm-base` (Rust & Dart `codegen`), and pins shared `CARGO_HOME`, `RUSTUP_HOME`, `PUB_CACHE`, `FVM_CACHE_PATH`, `GRADLE_USER_HOME`, `ANDROID_HOME`, `CP_HOME_DIR`, `JAVA_HOME`, and Python/ML cache homes.
  - CoW-clones pool `.venv`s, seeds `.mypy_cache`, adds optional `codegen` capability to `flutter-quality.schema.json`, and gates `cargo`, `pytest`, and `mypy` via host heavy slots (`tests/test_rwc_*.py`, Section 30 in `scripts/verify.sh`).
- **Gate 4 Code-Tree Equivalence Fast-Path & Host Heavy Semaphore (`skills/quality_check/resources/scripts/_host_heavy_semaphore.py`, `verify_polyglot_registry.py`, `scripts/estimate_heartbeat.py`)**:
  - Adds `fcntl.flock`-backed cross-repo heavy-capability serialization (`K=2` default via `host_heavy_concurrency` / `D3NEXUS_HEAVY_QUALITY_SLOTS`), wave `max()` duration estimation, and `build/quality/gate4_receipt.json` certification (`--mark-gate4-complete`) plus metadata-only rebinding (`--rebind-if-code-unchanged`) (`tests/test_gfhs_*.py`, Section 28 in `scripts/verify.sh`).
- **Tasks Dashboard Pool CRUD, Quota Sync & Chosen-Profile Persona Selector (`scripts/model_discovery.py`, `scripts/agy_profile_pool.py`, `scripts/agy_quota.py`, `skills/check-tasks/`, `skills/check-quota/`)**:
  - Adds `GET /api/agy-pool/discover`, `POST /api/agy-pool/add`, and `POST /api/agy-pool/remove`, top-right `+ Add Profile` modal (`#modal-add-agy-profile`), and `500ms` `user-select: none` long-click profile removal preserving the 7-column table layout.
  - Adds `agy_profile_pool.sync_cached_quota`, `agy_profile_leases.json` `mtime_ns`/`size` warmup cache invalidation in `TasksServer`, `Pool Profiles` quick filter pill, and `postMessage({ action: "quota_refreshed" })` refresh notifications from `quota_dashboard.html`.
  - Adds `scripts/model_discovery.py`, `GET /api/personas/models`, `POST /api/personas/models/rescan`, and `POST /api/personas/binding` for chosen-profile `agy` + dynamic-regex `claude` + `codex` scanning, auto-registration, stale-response sequence guards, and compact inline `Persona Bindings` selectors (`tests/test_tdp_*.py`, `tests/test_tasks_dashboard_pool_persona_e2e.py`, Section 32 in `scripts/verify.sh`).
- **Shared Bookkeeping Exemptions (`scripts/_bookkeeping_paths.py`)**:
  - Centralizes clean-tree bookkeeping exemptions shared across `run_external_review.py` and `verify_polyglot_registry.py` (`tests/test_bookkeeping_paths.py`, Section 31 in `scripts/verify.sh`).

### Changed

- **Worker Slot Window Title & Settings Restoration (`scripts/resume_context.py`, `run_external_review.py`)**:
  - Skips `window.title` mutations inside ephemeral worker slots and losslessly restores `before_vscode_settings` after external review runs.
- **Dispatch & Observation Anchoring Hardening (`hooks/session-start`, `scripts/dev_config.py`, `skills/flutter-quality-check/`, `skills/task-observer/`)**:
  - Fast-fails a second write-mode `dev_config.py dispatch` into a checkout with a live writer (`slot_busy`), enforces read-only Flutter formatting (`--set-exit-if-changed -o none`), skips date-named files when allocating `task-observer` IDs (`tests/test_task_observer_id_allocator.py`), and injects `D3NEXUS_OBS_DIR` from `hooks/session-start`.

### Fixed

- **Formatting Hygiene & Symlink-First Worktree Scans (`tests/test_rwc_python_cache_env.py`, `tests/test_rwc_python_gating.py`, `scripts/_worktree_storage.py`, `scripts/worktree_gc.py`)**:
  - Fixes symlink-first traversal guards in worktree scanners and formats `test_rwc_python_cache_env.py` and `test_rwc_python_gating.py` so `ruff format --check` passes across all 124 Python targets.

## 1.36.0 — 2026-11-28

Delivers the **Open-Closed 6-Stack Polyglot Quality & Lifecycle Architecture**, **Shift-Left `QualityPlanResolver` (`d3nexus resolve-quality`) & Fail-Closed Gate 2 / Plan Contract Guards**, **Unified Layered External Review Configuration (`/d3nexus:dev-config review`)**, **Priority-Only Profile Pool Routing**, and **Observer Hardening Batches 1 & 2**.

### Added

- **Shift-Left `QualityPlanResolver` & CLI (`skills/dev-implementation/resources/scripts/resolve_task_quality_plan.py`, `bin/d3nexus`)**:
  - Introduces the fifth Open-Closed lifecycle contract (`d3nexus resolve-quality --files <planned_files> [--repo-root <dir>] [--base-ref <ref>] [--json]`, Python 3 stdlib, `< 0.10s` in-process, zero LLM tokens).
  - Emits 5–10 stack-filtered lines resolving canonical/forbidden test globs, paired source rules, dual Web V8 LCOV unit + Playwright `# tier: C2` requirements, monotonic `coverage_floors.json` ratchets, referencing `?v=` cache-bust templates (`*.html`, `*.astro`, `*.jinja`, `*.jinja2`), and `$D3NEXUS_KIT/skills`-interpolated `<allowed_files>`-scoped `TIER-B` commands.
- **Fail-Closed Gate 2 & Standalone Plan Contract Guards (`skills/dev-implementation/resources/scripts/check_task_contract.py`)**:
  - Adds `--check-plan <plan.md>` for `/writing-plans` deliverables alongside Epic Gate 2 (`--design`).
  - Blocks unexpanded `{skills_dir}`/`{base_ref}` placeholders, bare `npx` without `--no-install`, full-repo Python `ruff`/`mypy` runs on intermediate tasks (`Task 1..N-1`), missing JS V8 LCOV unit tests in LCOV `diff_coverage` repos, `test_routing` layout/pairing violations, malformed `*-quality.json` manifests, and missing referencing templates when modifying existing `.js`/`.css` assets.
- **Open-Closed 6-Stack Lifecycle Registry & Portable Hunk Diff-Coverage (`_stack_lifecycle_registry.py`, `check_diff_coverage.py`, `skills/web-quality-check/`)**:
  - Standardizes `TierBContractAdapter`, `PoolWorkspaceStrategy` (combining `symlink` binary caches with macOS `cp -c -R` APFS copy-on-write `.dart_tool/` trees), suffix-scoped `TriageSurfaceRegistry`, and `TierCTaxonomy` (`Tier C1` host/VM `< 5s` vs `Tier C2` `Needs:`-gated runtime suites) across Python, Flutter, Rust, Web, Android, and iOS.
  - Adds `check_diff_coverage.py` supporting LCOV, Cobertura XML, and JaCoCo XML dual-floor + hunk-level diff coverage and `--package-floors <coverage_floors.json>` (`enforced_coverage_pct`) monotonic ratchets.
  - Syncs all 6 `*-quality.schema.json` provider schemas (`test_routing`, `coverage.package_floors`, `standards_catalog`, Flutter `architecture`, Rust/Web/Python `cache_enable` & `cache_purge`, and `^contracts_[a-z0-9_]+$` pattern capabilities).
- **Unified External Review Configuration (`scripts/persona_config.py`, `scripts/dev_config.py`, `run_external_review.py`, `lifecycle_runner.py`)**:
  - Centralizes external review provider/model priority, round/pass limits, and severity/auto-fix thresholds under `/d3nexus:dev-config review`, `limits`, and `thresholds` with layered global + repo override resolution.
- **Architecture Blueprint & Ecosystem Coverage Documentation (`docs/architecture/`)**:
  - Adds [docs/architecture/polyglot-quality-lifecycle-handoff.md](docs/architecture/polyglot-quality-lifecycle-handoff.md) and [docs/architecture/shift_left_upgrade_and_ecosystem_coverage_report.md](docs/architecture/shift_left_upgrade_and_ecosystem_coverage_report.md).

### Changed

- **Priority-Only Pool Routing (`scripts/agy_profile_pool.py`, `scripts/dev_config.py`)**:
  - Retires `dev-config set --profile` overrides so worker pool acquisition strictly honors global priority order and live quota gates.
- **Deduplicated 4-Profile Manifest Scaffolder & Lean Planning Hooks (`scaffold_quality_manifest.py`, `dev-designer`, `writing-plans`)**:
  - Separates `pr_diff_audit`/`pr_impact` (`pr` only) from `workspace_audit`/`workspace_impact` (`epic`, `scheduled`, `release`), enforces `npx --no-install`, moves online `cargo audit` out of `pr`/`epic`, and replaces legacy prose instructions in `dev-designer` and `writing-plans` with 2–3 line `d3nexus resolve-quality` / `--check-plan` hooks.

### Fixed

- **Multi-Target `TIER-B` Prefix & Monorepo Wrapper Matching (`check_task_contract.py`, `_stack_lifecycle_registry.py`)**:
  - Supports multi-target `uv run mypy --strict src tests` and `ruff check ... .`, bidirectional `mise exec --` unwrapping, monorepo directory wrappers (`uv --directory`, `npm --prefix`), `{skills_dir}` normalization, and numeric `task_NN_<slug>` ordering.
- **Gate 4 Stale Receipt Hygiene & Tasks Server Portability (`verify_polyglot_registry.py`, `integrate_branch.py`, `tasks_server.py`)**:
  - Automatically unlinks stale `build/quality/gate4_receipt.json` when `epic`/`release` verification returns `FAIL` or `BLOCKED`, warns on dirty tracked files during `noop` branch integration, and hot-reloads kit modules in `tasks_server.py` without hardcoded host paths.

## 1.35.2 — 2026-11-26

Fixes clipboard copy actions in the Check-Quota account info modal (email, CLI command, and login command), including when embedded inside the Tasks Dashboard iframe.

### Fixed

- **Check-Quota Account Info Clipboard Copy (`skills/check-quota/resources/dashboard/quota_dashboard.html`, `skills/check-tasks/resources/dashboard/tasks_dashboard.html`)**:
  - Adds `allow="clipboard-write; clipboard-read"` to `#quota-iframe` in `tasks_dashboard.html` so cross-port embedded Quota modals can access the Clipboard API.
  - Introduces a unified `copyTextToClipboard()` helper with automatic `textarea` + `document.execCommand("copy")` fallback and toast feedback for `copyInfoEmail()`, `copyInfoCliCmd()`, `copyLoginCmd()`, and `copyProfileNameToClipboard()`.

## 1.35.1 — 2026-11-26

Adds safe, clean-only worktree and worker-slot cleanup when moving an epic to **Pending** or **Cancelled** from the Tasks UI to free disk space without risking uncommitted work.

### Added

- **Safe Clean-Only Worktree Removal on Pending / Cancel (`skills/check-tasks/resources/scripts/tasks_server.py`, `skills/check-tasks/resources/dashboard/tasks_dashboard.html`)**:
  - Adds `_cleanup_epic_worktrees_if_clean()` and `remove_worktree` support on `POST /api/epic/execution-state`, removing clean `.worktrees/<slug>` and `-slot-*` checkouts + running `git worktree prune` while preserving `.devtool/epic/<slug>/` and the git branch `epic/<slug>`.
  - Protects dirty worktrees (`git status --porcelain -uall` non-empty) from removal, reporting them in `worktree_cleanup.skipped_dirty` with a warning toast instead of force-deleting uncommitted files.
  - Adds a default-checked *"Remove worktree & worker slots to free disk space"* checkbox to the Pending / Cancel confirmation modal.
  - Adds `test_remove_worktree_clean_and_preserve_dirty` in `tests/test_tasks_ui_epic_execution_tabs.py`.

## 1.35.0 — 2026-11-26

Delivers **Zero-Pause AUTO MODE Alignment**, **Immediate Tasks UI Confirmation Clearing**, **Section II Execution Tabs (`Doing` / `Pending` / `Cancelled`) with Kanban & Epics Overview Sync**, **Check-Quota Dynamic Google Profile Discovery**, and **Native CLI Trajectory Audit Hardening**.

### Added

- **Tasks UI Execution Tabs (`Doing` / `Pending` / `Cancelled`) & Confirmation Reason Modal (`scripts/_state_envelope.py`, `skills/check-tasks/`)**:
  - Adds non-destructive local state persistence in `.devtool/state/epic_execution_state.json` (`read_epic_execution_states`, `set_epic_execution_state`) mirrored across root and worktrees, automatically clearing active `pending_decision` alerts when an epic moves to `pending` or `cancelled`.
  - Adds `POST /api/epic/execution-state` in `tasks_server.py` with strict slug, repository, state, and required-reason validation.
  - Adds 3 execution tabs (`Doing`, `Pending`, `Cancelled`) in Section II (*Worktree & Profile (PIC) Execution*) displaying all active epics in `Doing` (including pre-handoff Stage 1/2 epics), `Pending`/`Cancel` buttons with a required-reason confirmation modal, `Resume` button on `Pending`/`Cancelled` cards, and height-locked panels with top-center empty states to prevent layout shifts.
  - Adds a 3-way `Doing` / `Pending` / `Cancelled` filter in the Kanban Dashboard sidebar (defaulting to `Doing`) with stable board height, expands **Epics Overview** to 5 synced cards (`In-Progress`, `Pending`, `Backlog`, `Done`, `Cancelled`), and adds vertical scrolling to the `Strategic Notes` textarea.
  - Adds `tests/test_tasks_ui_epic_execution_tabs.py` (unit, API, and 9-step Headless Chrome CDP E2E suite) registered in `scripts/verify.sh`.
- **Dynamic Google Profile Data Discovery (`skills/check-quota/`, `scripts/agy_quota.py`)**:
  - Dynamically fetches Google tier, email, and license metadata for Antigravity profiles and updates the Quota Dashboard UI.

### Changed

- **End-to-End Zero-Pause AUTO MODE (`rules/CRITICAL_RULES.md`, `skills/dev-lifecycle/`, `skills/principal-review/`, `skills/dev-implementation/`, `skills/cross-model-review/`, `skills/finishing-a-development-branch/`)**:
  - Removes redundant confirmation prompts during `/principal-review` rounds (when all findings verify `Valid` with zero halt triggers), after `package_epic.py`, at Gate 3 worktree bootstrap, during `/cross-model-review` rounds in AUTO MODE (`Triển khai (tự động)`), and merges Gate 5 + `/finishing-a-development-branch` Step 4 into a single final confirmation menu.

### Fixed

- **Immediate Tasks UI Human-Confirmation Alert Clearing (`skills/check-tasks/resources/scripts/check_tasks.py`, `scripts/resume_context.py`, `run_external_review.py`, `manage_worker_pool.py`, `lifecycle_runner.py`)**:
  - Clears `pending_decision.json` and writes non-paused active heartbeats immediately upon `--clear-decision`, `--confirm-fixes`, active review phases, and active worker-pool `init`/`working`/`review` syncs (preserving `quota_low`/`model_unavailable` alerts during `cleanup()`).
  - Updates `check_tasks.derive_lifecycle_state()` to detect active non-paused heartbeats and live `quality_active.json` runs so the red `HUMAN DECISION REQUIRED` banner clears immediately upon resuming AUTO MODE.
- **Native CLI Trajectory Detection (`skills/audit-account-block/`)**:
  - Recognizes native CLI trajectories to prevent false-positive foreign trajectory alerts.

## 1.34.0 — 2026-11-21

Delivers **Task-Level Mechanical Verification Hardening (`task_level_mechanical_verification`)** across `dev-lifecycle`, `dev-designer`, `dev-implementation`, and `subagent-driven-development`: mandatory `REGRESSION` test suite rows, full `Allowed files` static and architectural coverage (`TIER-B`), anti-tamper `Definition of Done` checkbox locks, and clear role demarcation between Programmer mechanical checks and semantic/Cross-Model review.

### Added

- **Mandatory `REGRESSION` Row & Downstream Caller Test Suites (`skills/dev-lifecycle/`, `skills/dev-designer/`, `skills/dev-implementation/`, `check_task_contract.py`)**:
  - Requires every task specification to include at least one `REGRESSION` row covering touched module suites and all Downstream Callers identified in `Impact Analysis and Blast Radius`.
  - Enforces `check_regression_coverage` in `check_task_contract.py` across all non-historical tasks, rejecting specs where regression test suites are omitted.
- **Expanded `TIER-B` Static & Architectural Coverage Across All `Allowed files`**:
  - Expands static lint, format, and typecheck commands (`ruff check`, `ruff format --check`, `mypy --strict`, or stack equivalents) to validate all production and test files listed in `Allowed files`, banning single-file scanning.
  - Enforces explicit architectural boundary checks (`lint-imports` or contract validators) when a task touches cross-module imports or interface contracts.
- **Strict `Definition of Done` Checkbox Locking & Anti-Tamper Enforcement (`check_task_contract.py`, `sync_task_status.py`, `run_task_checks.py`)**:
  - Enforces that no task can transition to `status: "done"` (or record `completedAt`) while any uncompleted `- [ ]` checkbox remains.
  - Requires completed checkboxes to include post-reference mechanical notes (e.g. `(V1) — exit 0, 42 passed`).
  - Implements anti-tamper validation in `check_task_contract.py` (`TASK_TAMPERED_ERROR`) preventing subagents from deleting checkboxes or mutating criteria clauses before `(Vn)` references.
- **Division of Labor: Mechanical Execution vs. Semantic Review**:
  - Mandates that Role 2.3 Programmer executes and passes all mechanical verification rows (RED → GREEN → REGRESSION → TIER-B → TIER-C) for every task.
  - Exempts standard mechanical tasks from redundant per-task LLM/Cross-Model reviews, focusing external and principal reviews on semantic/architectural boundaries, high-risk items, and Gate 4 synthesis.

### Changed

- **Task Governance & Verification Grammars (`skills/dev-designer/references/verification-row-grammar.md`, `skills/dev-designer/references/verification-rows.md`, `skills/dev-designer/references/task-template-examples.md`, `skills/dev-lifecycle/references/governance-checklists.md`)**:
  - Standardizes the 5-phase verification row lifecycle (`RED`, `GREEN`, `REGRESSION`, `TIER-B`, `TIER-C`) with explicit bash syntax and evidence logging.
  - Updates task reviewer prompts, implementer prompts, and worker execution rules to align with DoD mechanical result citations and regression suite requirements.

## 1.33.1 — 2026-11-19

Aligns built-in Antigravity (`agy`) orchestrator and Neon model catalogue aliases with live CLI model IDs, ensures `orchestrator` + `g1-pro` infers the `argonWeekly` quota pool, and classifies invalid CLI model selections as `model_unavailable`.

### Fixed

- **Built-In `agy` Catalogue & `orchestrator-argon` ID Alignment (`scripts/personas.default.json`)**:
  - Updates `orchestrator-argon` from unrecognized `gemini-pro-orchestrator-argon` to `gemini-pro-orchestrator-g1-pro` (`efforts: ["none"]`, `quota_pool: "argonWeekly"`).
  - Replaces retired `carbon` (`gemini-4-carbon-{effort}`) and `orchestrator-carbon` (`gemini-pro-orchestrator`) aliases with `neon` (`gemini-4-neon-{effort}`, `efforts: ["low", "medium", "high", "xhigh"]`) and `orchestrator-neon` (`gemini-pro-orchestrator-neon`, `efforts: ["none"]`).
- **Argon Weekly Inference & Invalid-Model Failure Classification (`scripts/persona_config.py`)**:
  - Updates `derive_quota_pool` to infer `argonWeekly` for `agy` model IDs containing both `orchestrator` and `g1-pro` even when `quota_pool` is omitted.
  - Adds `invalid model selection` and `not recognized as a known model` to `_MODEL_FAILURE_PATTERNS` so invalid CLI model rejections classify cleanly as `model_unavailable`.

### Changed

- **Skill Documentation & Regression Coverage (`skills/dev-config/SKILL.md`, `tests/test_agy_effortless_models.py`)**:
  - Updates `dev-config` quick examples and model/pool descriptions to reflect `neon`, `orchestrator-neon`, and `orchestrator-argon` (`gemini-pro-orchestrator-g1-pro`), and expands regression coverage for `g1-pro` pool derivation and invalid model classification.

## 1.33.0 — 2026-11-18

Delivers **Task Review Cap, Blocker-Only Triage & Two-Tier Risk Short-Circuit (`review_cap_and_risk_triage`)** across `dev-lifecycle` and `dev-implementation`, **Antigravity Orchestrator Aliases & Effortless Models (`agy_orchestrator_and_effortless_models`)** in `dev-config`, **Check-Quota Dynamic Models & Multi-Strategy Review Action (`check_quota_dynamic_models_and_review_action`)**, **Dynamic 4-Provider Account Tiers** in `/check-quota`, and **Kanban Scroll, Width & Stage Telemetry Fixes** in `/check-tasks`.

### Added

- **Task Review Cap, Blocker-Only Triage & Two-Tier Risk Short-Circuit (`scripts/persona_config.py`, `scripts/personas.default.json`, `scripts/dev_config.py`, `scripts/resume_context.py`, `skills/dev-implementation/resources/scripts/manage_worker_pool.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, `tests/test_trc_*.py`)**:
  - Adds configurable `task_review_limits` (`max_task_review_passes = 2`, `max_fix_passes = 1`) resolved by `resolve_task_review_limits` with strict `type(v) is int` validation and surfaced in `dev_config.py status`.
  - Captures non-destructive `pass1_tree_sha` worktree snapshots via a temporary `GIT_INDEX_FILE` (`capture_slot_tree_sha`), leaving working trees and shared git indexes untouched.
  - Adds `--review-pass {1,2}`, `--pass1-tree-sha`, and `--blockers-file` to `resume_context.py` so Pass 1 establishes a strict `APPROVED|CHANGES_REQUESTED` (`blockers` / `observations`) contract and Pass 2 runs in Delta-Only mode.
  - Adds Coercion Guard (`normalize_task_review_payload`) and Two-Tier Risk Triage (`triage-fix` Tier 1 deterministic heuristic and `tier2-short-circuit` bounded Role 2.2 check) plus `finalize-slot` mechanical gates in `manage_worker_pool.py`.
  - Records append-only audit trail entries (`pass2_residual_logged_on_cap`, `tier1_triage_short_circuit`, `tier2_triage_short_circuit`) in `review_audit_notes.jsonl` and brings `LifecycleRunner` into full parity.
  - Registers 4 verification suites (`tests/test_trc_persona_limits.py`, `tests/test_trc_reviewer_briefs_and_governance.py`, `tests/test_trc_worker_pool_triage.py`, `tests/test_trc_runner_and_acceptance.py`) in `scripts/verify.sh`.
- **Antigravity Orchestrator Aliases & Effortless Models (`scripts/dev_config.py`, `scripts/persona_config.py`, `scripts/personas.default.json`, `skills/dev-config/SKILL.md`, `tests/test_agy_effortless_models.py`)**:
  - Adds Antigravity `orchestrator` model aliases and effortless model support across `dev-config set` and `dev-config models add` defaults, verified by `tests/test_agy_effortless_models.py`.
- **Dynamic Quota Models, Shared Argon Guard & Review Action (`scripts/agy_quota.py`, `scripts/types/quota_dashboard.types.ts`, `skills/refresh-session/resources/scripts/refresh_session.py`, `skills/dev-implementation/resources/scripts/run_external_review.py`, `skills/check-tasks/resources/scripts/tasks_server.py`, `tests/test_cqra_*.py`)**:
  - Discovers Antigravity models dynamically via `FetchAvailableModels` with static fallback and exposes `argonMode` (`PRO_ARGON`, `ULTRA_ARGON`, `PRO_HYDROGEN`, `ULTRA_CARBON`) in quota payloads and UI badges.
  - Suppresses redundant shared-pool Argon pings in `/refresh-session` and renders dynamic badges, model rosters, and shared pool rows in `quota_dashboard.html`.
  - Standardizes `Proposed:` action lines across external and local review prompts and extracts multi-strategy proposed actions plus prefill triage in `run_external_review.py`, `tasks_server.py`, and `tasks_dashboard.html`.
- **Dynamic 4-Provider Account Tiers (`scripts/agy_quota.py`, `scripts/types/quota_dashboard.types.ts`, `skills/check-quota/resources/dashboard/quota_dashboard.html`, `tests/test_check_quota_dynamic_provider_tiers.py`)**:
  - Normalizes dynamic account tiers, priority ordering, and `accountMeta` across Antigravity (`GOOGLE`), Claude (`ANTHROPIC`), Codex (`OPENAI`), and Kiro (`AWS`), adding dynamic provider badges, an account info modal, the Ultra Carbon-Argon row, and priority sorting in `quota_dashboard.html`.
- **Kanban & Stage Telemetry Fixes (`skills/check-tasks/resources/dashboard/tasks_dashboard.html`, `skills/check-tasks/resources/scripts/check_tasks.py`, `tests/test_check_tasks_kanban_and_telemetry_fixes.py`)**:
  - Pins Kanban Overview, unifies 5-column horizontal wheel scrolling (`Shift+Wheel`) at `210px` column width, fixes 16-card collapse and priority badge / epic chip right-edge clipping, scopes pipeline telemetry per epic, drops orphan stage prefixes, and adds Chrome CDP E2E assertions.

### Changed

- **Four-Persona Review & Governance Contracts (`rules/CRITICAL_RULES.md`, `skills/dev-lifecycle/`, `skills/dev-implementation/`, `skills/subagent-driven-development/`)**:
  - Clarifies Role 2.1 vs. bounded Role 2.2 `tier2-short-circuit` responsibilities, blocker-only reviewer output schemas, and Pass 2 residual logging without violating Rule 8 separation of duties.

## 1.32.0 — 2026-11-18

Delivers **Four-Persona Governance & Model Configuration (`dev-config`)** across `dev-lifecycle`, introducing the 4-role model (`Human Architect 1.0`, `AI Architect & Reviewer 2.1`, `Orchestrator 2.2`, `Programmer 2.3`), 4-layer persona model resolution (`persona_config.py`, `dev_config.py`), the global **Antigravity (`agy`) Profile Pool & Exclusive Lease Engine** (`agy_profile_pool.py`, `agy_dispatch.py`), proactive turn-budget and quota-gate checkpoints, **English-Only SSOT & Vietnamese Mirror Isolation** (Rule 11), and `/check-tasks` dashboard persona & quota alert synchronization.

### Added

- **Four-Persona Governance & `dev-config` CLI / Skill (`skills/dev-config/SKILL.md`, `scripts/dev_config.py`, `scripts/persona_config.py`, `scripts/personas.default.json`, `docs/dev-config-quick-guide.{en,vi}.md`)**:
  - Formalizes four distinct personas: Role 1.0 (`Human Architect`), Role 2.1 (`ai_architect_reviewer`), Role 2.2 (`orchestrator`), and Role 2.3 (`programmer`).
  - Resolves persona bindings across four layers (`Kit defaults -> Global $REAL_HOME/.d3nexus/personas.json -> Project .agents/config/personas.json -> CLI flags`), shipping 7 presets (`default`, `gemini-saver`, `claude-hybrid`, `all-hydrogen`, `codex-kiro`, `all-claude`, `all-codex`) and runtime catalogue management (`models`, `models add`, `models remove`, `Kiro Sonnet`).
  - Adds one-command `--provider agy|claude|codex` quick-setup and flag-based `set PERSONA [--provider ...] --model M --effort E [--profile NAME|auto]` with lower-layer profile inheritance cleanup when higher layers bind a non-`agy` CLI.
  - Supports profile-scoped low-quota mode (`low-quota on|off`), configurable orchestrator turn budgets (`checkpoint --turns N`), and pre-wave quota gates (`quota-check`).
- **Global `agy` Profile Pool, Exclusive Leases & Pooled Dispatch (`scripts/agy_profile_pool.py`, `scripts/agy_dispatch.py`)**:
  - Manages priority-ordered Antigravity profile pools (`$REAL_HOME/.d3nexus/agy_profiles.json`) and atomic file-locked leases (`$REAL_HOME/.d3nexus/agy_profile_leases.json`) with `profiles list|add|remove|release|clear|probe|discover`.
  - Launches non-host profiles safely through `zsh -ic 'ag_run "$0" cli "$@"'` after verifying `_ag_link_ok`, `_ag_rel_link`, and `ag_run` helper definitions, rotating automatically on pre-work quota errors (`HEAD` and working tree clean) and halting cleanly on `quota_midrun` or `no_profile` without silent model switching.
- **Checkpoints, Structured Briefs & Risk-Tiered Remediation (`scripts/resume_context.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, `skills/dev-implementation/resources/scripts/_epic_docs.py`)**:
  - Adds structured checkpoint events (`gate2_tasks_locked`, `subagent_returned`, `wave_merged`, `model_unavailable`, `turn_budget`, `low_quota_stop`, `quota_low`) and persona-scoped JSON briefs (`task-implementer`, `task-reviewer`, `fix-planner`, `review-fixer`, `gate4-verifier`).
  - Routes low-risk Stage 3 fixes directly to Role 2.3 `review-fixer` (`fast-track`) while routing high-risk findings (`Critical`, escalation markers, repeated check failures) through Role 2.1 `fix-planner` (`apply-plan` / `ESCALATE`).
- **English-Only SSOT, Vietnamese Mirror Isolation & Ownership Expansion (`rules/CRITICAL_RULES.md`, `skills/dev-implementation/resources/scripts/check_task_contract.py`, `check_epic_readiness.py`, `sync_task_status.py`)**:
  - Enforces Rule 11 (`*.vi.md` exclusion from agent context, searches, briefs, and review bundles unless explicitly requested by Role 1.0) and deterministic English document resolution (`_epic_docs.py`).
  - Expands glob and directory claims in task `Allowed files` ownership validation so overlapping task claims are caught at readiness and contract checks.
- **Dashboard Persona & Quota Alert Sync (`skills/check-tasks/resources/scripts/check_tasks.py`, `skills/check-tasks/resources/dashboard/tasks_dashboard.html`)**:
  - Surfaces active persona bindings, checkpoint states, wave-0 labels, and quota-stop alerts in `/check-tasks` while suppressing stale halt banners on completed epics.
- **Four-Persona Governance Verification Suites (`tests/test_fpg_*.py`, `scripts/verify.sh`)**:
  - Registers 13 comprehensive test suites covering persona config, provider shortcuts, `agy` profile pool & dispatch, checkpoints, runner personas, English-only & ownership checks, dashboard sync, and E2E acceptance.

### Changed

- **Lifecycle Rules, Handoff Prompts & Documentation (`rules/CRITICAL_RULES.md`, `skills/dev-lifecycle/`, `skills/dev-implementation/`, `docs/lifecycles.{en,vi}.md`, `docs/context-memory-quick-guide.{en,vi}.md`)**:
  - Replaces legacy Tri-Role labels with the Four-Persona model across rules, skills, handoff emitters, and architecture guides, and slimmed `dev-implementation/SKILL.md` into dedicated reference modules (`entry-point-and-resume.md`, `gate4-semantic-integrity.md`, `worker-execution-rules.md`).
  - Requires `--base <ref>` on `run_external_review.py run` invocations across rules, skills, and docs.

## 1.31.0 — 2026-11-15

Delivers the **Epic History Modal** with append-only event stream archival, review tab performance optimizations, **Action Alerts & English UI** unification in `/check-tasks`, **Dynamic Claude Quota Buckets** & macOS multi-schedule hardening in `/check-quota`, and the **Argon Orchestrator / Hydrogen Subagent Role Matrix** across `dev-lifecycle`.

### Added

- **Epic History Modal & Append-Only Event Stream (`skills/check-tasks/`, `scripts/_state_envelope.py`)**:
  - Adds `/api/epic/history` backed by `harvest_epic_history`, append-only event stream logging, and dual archival for completed/abandoned epics.
  - Renders a 4-tab modal (`Timeline`, `Tasks`, `Principal Review`, `Cross-Model Review`) directly from Project Epics Roadmap items with shared pipeline stepper, task evidence expanders, and Chrome CDP E2E coverage (`tests/test_cehm_*`).
- **Action Alerts & English UI Unification (`skills/check-tasks/`)**:
  - Unifies 4-location confirmation alerts and English dashboard UI, with active epic priority and multi-epic blocker aggregation.
- **Dynamic Claude Quota Buckets & Schedule Hardening (`skills/check-quota/`)**:
  - Supports dynamic Claude quota buckets in CLI and Web UI, 3-bucket activation, FREE gating, macOS multi-schedule support, Argon expired reset & live 5H session detection, and fallback CLI OAuth token file checks.
- **Argon Orchestrator & Hydrogen Subagent Role Matrix (`skills/dev-lifecycle/`, `docs/lifecycles.{en,vi}.md`)**:
  - Unifies AI Assistant (Role 2.2) as Argon Orchestrator and Role 2.3 subagent as Hydrogen (`xhigh`) across handoff prompts, skills, and bilingual lifecycle documentation.

### Changed

- **Epic History Modal & Review Tab Performance (`skills/check-tasks/resources/dashboard/tasks_dashboard.html`, `tasks_server.py`, `check_tasks.py`)**:
  - Routes `switchEpicHistoryReviewRound` through `/api/review` with a client-side `reviewCache` instead of re-fetching `/api/epic/history` on every round switch.
  - Lazy-loads verbatim `raw_output` on `<details>` expand (`include_raw=0` by default in modal fetches), reducing JSON payload size and DOM rendering overhead.
  - Adds a thread-safe `(st_mtime_ns, st_size)` cache (`_REVIEW_PARSE_CACHE`) in `parse_review_results` and wraps `harvest_epic_history` in `_scan_cache_scope()`.
- **Test Isolation (`skills/refresh-session/`)**:
  - Isolates `refresh-session` Darwin schedule tests from host LaunchAgents.

## 1.30.0 — 2026-11-14

Delivers real-time **Lifecycle Stage Telemetry & Stage Progress UI** across the `/check-tasks` dashboard and terminal monitor, enabling early Stage 1 activation right after brainstorming, a 6-stage interactive stepper with detailed sub-step descriptions, dynamic event logging, weighted stage progress allocation, and an overview stage badge on the Kanban Epics card.

### Added

- **Early Stage 1 Activation & Lifecycle Visibility (`skills/check-tasks/resources/scripts/check_tasks.py`, `skills/dev-lifecycle/`)**:
  - Automatically activates and displays epics on `/check-tasks` immediately upon spec or brainstorming completion (`Stage 1 Inception`), giving complete visibility of the dev-lifecycle progression before task decomposition.
  - Supports early tracking of design status, BDD readiness, and principal review gates before worktree creation.
- **Granular Sub-Step Activity Telemetry (`scripts/_state_envelope.py`, `skills/check-tasks/resources/scripts/check_tasks.py`)**:
  - Emits real-time, human-readable activity descriptions for every lifecycle phase:
    - Quality Check: tracks PyCore testing, unit test execution, integration suites, and architecture audits.
    - External Reviews: tracks Principal Review and Cross-Model Review rounds (`Codex -> Kiro -> Claude -> agy`), model evaluation, triage table generation, finding remediation, and verification loops.
    - Task Implementation: shows active task ID, execution wave, and worker state.
  - Adds rolling ring-buffer event history (`add_stage_event`, `MAX_STAGE_EVENTS = 50`) to capture chronological stage milestones without unbound memory growth.
- **Interactive 6-Stage Stepper & Event Logs UI (`skills/check-tasks/resources/dashboard/tasks_dashboard.html`)**:
  - Renders a modern 6-stage stepper (Inception, Design, Packaging, Implementation, Review, Finished) with animated pulsing glow indicators for the active stage and green checkmarks for completed stages.
  - Displays a dedicated sub-step activity badge and an expandable slide-out event logs drawer showing timestamps and chronological lifecycle transitions.
  - Adds an overview stage badge directly onto the `TIẾN ĐỘ EPICS` sidebar card, providing quick at-a-glance status across all repositories without opening epic modals.
- **Weighted Progress Allocation & 100% Completion Discipline**:
  - Rebalances epic progress calculations across lifecycle stages: Inception (5%), Design (15%), Implementation (50%), Review (20%), Finished (10%).
  - Guarantees task progress shows 100% when all tasks reach `done`, and overall progress cleanly converges to 100% upon Gate 5 approval.

### Changed

- **Worker Pool Slot Worktree State Isolation (`scripts/_state_envelope.py`, `skills/dev-implementation/resources/scripts/sync_task_status.py`)**:
  - Explicitly excludes ephemeral slot worktrees (`-slot-N`) from runtime `.devtool/state` mirror replication, eliminating race conditions and merge conflicts between concurrent task workers.
- **E2E Acceptance Verification & Telemetry Test Suites (`tests/test_ltsp_*.py`, `tests/test_lifecycle_telemetry_and_stage_progress.py`, `scripts/verify.sh`)**:
  - Adds 4 comprehensive test suites (37 test cases) and Chrome DevTools Protocol (CDP) headless acceptance tests registered under Section 19 of `scripts/verify.sh`.

## 1.29.1 — 2026-11-14

Delivers automated **Kanban Task Status Synchronization & Heartbeat Slot Overlay**, embedding physical status transition gates directly in `dev-implementation` and `subagent-driven-development` workflows without rule bloat, adding `--status working|review|idle` and `--no-reset` to `manage_worker_pool.py`, mapping active worker slots directly onto the Kanban Dashboard without dirtying the main worktree, and propagating task identities and execution waves in `lifecycle_runner.py`.

### Added

- **Worker Pool Slot Synchronization & State Tracking (`manage_worker_pool.py`)**:
  - Adds `--status working|review|idle` and `--no-reset` flags to `manage_worker_pool.py sync`, recording active slot state, task IDs, and execution waves directly into `<epic_slug>.heartbeat.json`.
  - Supports `--status review` and `--no-reset` to preserve uncommitted worktree changes and test evidence across review and fix cycles.
  - Adds `--status idle` to reset worktrees and safely clear slot assignments upon task merge or unmerged rollback.
- **Heartbeat Slot Status Overlay on Kanban Dashboard (`check_tasks.py`, `tasks_dashboard.html`)**:
  - Automatically overlays active slot statuses from `<epic_slug>.heartbeat.json` onto Kanban tasks (`working` -> `in-progress`, `review` -> `review`), rendering slot badges (`slot-1`, `slot-2`) and updating task progress without dirtying tracked files in `main_wt`.
  - Expands `tasks_dashboard.html` epic progress summary to track and render active `Review` tasks alongside `Doing` and `Done` states.

### Changed

- **Physical Task Transition Gates (`skills/dev-implementation/SKILL.md`, `skills/subagent-driven-development/SKILL.md`)**:
  - Implements physical status transition gates directly in the workflow guides without bloating `rules/` (preventing Focus Dilution).
  - Explicitly requires synchronizing task status to `working`/`in-progress` before dispatching implementers, setting status to `review` before dispatching `task-reviewer`, and returning to `working` with `--no-reset` during fix loops.
  - Clarifies that tasks with Verification tables must run `sync_task_status.py task <task_id> done` and commit within the active worker slot before executing `manage_worker_pool.py merge`.
- **Autonomous Lifecycle Runner Slot Propagation (`lifecycle_runner.py`)**:
  - Updates `_run_pool_batch` to pass `task_id`, `active_wave`, and `status="working"` during slot synchronization, resetting slots to `idle` upon merge conflict or task failure.
  - Adds fallback in `_execute_single_task` to mark tasks `in-progress` before running single-worktree dispatches.
- **Handoff Prompts & Context Sync (`handoff-template.md`, `resume_context.py`)**:
  - Aligns receiving agent prompts and handoff templates with explicit slot sync commands (`--status working|review`).

## 1.29.0 — 2026-11-13

Introduces the interactive **Cross-Repo Tasks & Context Dashboard (`check-tasks`)**, **Token Throttling Optimization** across lifecycle & review scripts, **Runtime Sync & Dashboard Hardening** (atomic state envelopes, hybrid heartbeat estimation, single modal stack control, and worker pool hardening), plus **multi-format HLD status parsing**, **stale daemon auto-restart**, and the **embedded quota batch-schedule modal fix**.

### Added

- **Cross-Repo Tasks & Context Dashboard (`check-tasks`)** (`bin/check-tasks`, `skills/check-tasks/SKILL.md`, `skills/check-tasks/resources/scripts/check_tasks.py`, `skills/check-tasks/resources/scripts/tasks_server.py`, `skills/check-tasks/resources/dashboard/tasks_dashboard.html`):
  - Multi-repository harvester scanning active Git worktrees, Kanban tasks (`task_*.md`), Two-Tier memory (`PROJECT_LEDGER.md` vs `assistant_state.md`), and deterministic lifecycle FSM state.
  - Threaded HTTP daemon (`tasks_server.py`) with port collision protection, PID tracking, Rule 9 sanitized CLI/IDE launchers, per-epic PIC assignment, review modal inspection, and embedded Quota integration.
  - Dark Mode Web Companion featuring 4-repo focused tabs, Roadmap & Notes strategic panels, live Tier-2 telemetry, and zero-flicker signature-based polling updates.
- **Atomic Runtime State Envelope & Hybrid Heartbeat Estimator** (`scripts/_state_envelope.py`, `scripts/estimate_heartbeat.py`, `scripts/resume_context.py`):
  - Introduces atomic runtime state envelopes with canonical slug normalization, two-tier synchronization, dual-root/worktree summary prioritization, PIC transaction locking, and symlink containment checks.
  - Adds hybrid heartbeat estimation and live quality-check progress reporting for active implementation workers.
- **Multi-Format HLD Status Extraction & Stale Daemon Auto-Restart** (`skills/check-tasks/resources/scripts/check_tasks.py`, `skills/check-tasks/resources/scripts/tasks_server.py`, `skills/dev-implementation/resources/scripts/sync_task_status.py`):
  - Supports extracting and syncing HLD status across bold (`**Status:**` / `**Status**:`), Markdown tables, blockquotes, YAML code blocks, and headings, while guarding negations and preventing false `abandon` classification on `"superseded"` phrasing.
  - Adds `code_fingerprint` metadata sidecar and `/api/status` digest plus `--restart`, automatically replacing stale `tasks_server.py` daemons when backend scripts change or run against legacy pre-fingerprint processes.

### Changed

- **Token Throttling & Review Optimization** (`rules/CRITICAL_RULES.md`, `skills/dev-lifecycle/`, `skills/dev-implementation/`, `skills/principal-review/`, `skills/cross-model-review/`):
  - Adds diff-only external review, transcript isolation, silent Gate 4 checks, selective task reviewer gating, English-first worker orchestration, bilingual/contract guards, slimmed rule/skill references, parallel worker pool isolation/pruning, and fail-closed pool cleanup.
- **Dashboard & Quota Hardening** (`skills/check-quota/resources/dashboard/quota_dashboard.html`, `skills/check-tasks/resources/dashboard/tasks_dashboard.html`, `scripts/agy_quota.py`):
  - Implements single modal stack control and embedded overlay cleanup in `quota_dashboard.html`, alongside 96% completion ceiling telemetry and stable Roadmap table scroll preservation in `tasks_dashboard.html`.

### Fixed

- **Embedded Quota Modal Dismissal on Batch Schedule Toggle** (`skills/check-quota/resources/dashboard/quota_dashboard.html`, `tests/test_rsdh_quota_modal_stack.py`):
  - Updates `#batchScheduleBtn` icon/label spans in place and guards the document-level click listener against detached DOM nodes (`isClickInsideElementOrDetached`), preventing clicking **"Lên lịch nhiều tài khoản"** or **"Thoát chọn"** from closing the parent `#modal-quota` dialog.
- **Epic HLD Status Reconciliation**:
  - Marks completed quality provider epics (`provider_based_quality_check`, `python_quality_provider_and_onboarding`) as `Done` matching their completed tasks.

## 1.28.3 — 2026-11-11

Delivers multi-profile cache cleaning (`clean-cache`) reclaiming ~12 GB of disk space, implements synchronous 1.5s atomic launch lock and zero host fallback to prevent cross-profile account bleed during token rotation, decouples credential-user-scope across profiles, and streamlines autonomous lifecycle execution with automated cross-model review convergence.

### Added

- **Multi-Profile Cache Cleaner (`clean-cache`)** (`scripts/clean_antigravity_cache.py`, `bin/d3nexus`):
  - Adds standalone cleaner targeting Chromium bytecode (`CachedData`), Webview storage (`CacheStorage`), HTTP cache, stale `.vsix` extensions, and Docker installer leftovers across all Antigravity profiles, reclaiming ~12 GB of disk space without affecting settings, keychains, or sessions.
- **Synchronous 1.5s Atomic Launch Lock & Zero Host Fallback** (`~/.zshrc`, `scripts/agy_quota.py`, `skills/audit-account-block/references/profile-isolation-and-remediation.md`):
  - Completely removes `login.keychain-db` from `security list-keychains` during non-root profile GUI launch, eliminating silent fallback to the root `danhdue` account when launching unauthenticated or expired profiles.
  - Implements atomic filesystem lock (`/tmp/ag_launch.lock`) and synchronous 1.5s foreground blocking wait in `ag_run()`, serializing concurrent profile launches and preventing race conditions.
  - Integrates lock awareness into `agy()` wrapper, profile CLI commands, and `agy_quota.py` background operations to block command interleaving during the 1.5s keychain transition window.
- **Credential User Scope Decoupling (Vector 8)** (`skills/audit-account-block/SKILL.md`, `skills/audit-account-block/resources/scripts/audit_account_block.py`):
  - Detects and remediates cloned `credential-user-scope` files across profiles, assigning cryptographically unique identifiers (`u<16_hex_chars>`) to isolate Google Language Server instances.
- **Keychain Gemini Token Identity Bleed Audit & Purge** (`skills/audit-account-block/resources/scripts/audit_account_block.py`):
  - Audits actual OAuth identity stored in `gemini` generic-password entries and automatically deletes poisoned credentials in non-root profiles.

### Changed

- **Streamlined Autonomous Execution & Automated Cross-Model Review** (`rules/CRITICAL_RULES.md`, `skills/dev-lifecycle/`, `skills/dev-implementation/`):
  - Automates Gate 3 execution order calculation and worktree bootstrapping without intermediate manual confirmation pauses.
  - Transitions automatically from Gate 4 local PASS into cross-model review using configured provider priorities (`Claude -> Codex -> Kiro -> Argon`).
  - Relocates the Finish decision and Gate 5 sign-off strictly to Stage 4 (`finishing-a-development-branch`) after review convergence.
- **Contract Test Synchronization** (`scripts/test_lifecycle_document_contract.py`, `scripts/test_lifecycle_signals.py`):
  - Aligns lifecycle contract tests with the streamlined Tri-Role autonomous execution model and automated cross-model review convergence.

## 1.28.2 — 2026-11-10

Delivers automated multi-profile anti-abuse remediation, hardware fingerprint & device ID decoupling, AirDrop & host OS Keychain safeguards with zero CLI mutations, and synchronizes profile isolation rules across critical rules, agent guidelines, and safe provisioning workflows.

### Added

- **Hardware Fingerprint Decoupling & Telemetry Opt-Out** (`rules/CRITICAL_RULES.md`, `.agents/rules/profile_isolation_rules.md`, `skills/audit-account-block/references/profile-isolation-and-remediation.md`):
  - Enforces cryptographically independent SHA-256 `telemetry.machineId` and UUIDv4 `telemetry.devDeviceId` in every profile's `storage.json`, eliminating cross-account device cloning flags.
  - Mandates `"telemetry.telemetryLevel": "off"` in `settings.json` across all profiles, preventing Antigravity IDE and VS Code telemetry from leaking workspace paths (`backupWorkspaces`) to external cloud services.
  - Prohibits trajectory cloning (`conversation_summaries.db`, `agyhub_summaries_proto.pb`) to prevent foreign UUID querying and repetitive 403 `PERMISSION_DENIED` errors in background indexing.
- **Automated Profile Initialization Safeguard (`ag_run <profile> init`)** (`skills/audit-account-block/SKILL.md`, `skills/audit-account-block/references/profile-isolation-and-remediation.md`):
  - Integrates automated unique machine ID generation, devDeviceId assignment, telemetry opt-out, workspace path clearing, and trajectory cleanup into `ag_run init` workflow.

### Changed

- **AirDrop & Host OS Keychain Safeguard with Zero CLI Mutation** (`rules/CRITICAL_RULES.md`, `.agents/rules/profile_isolation_rules.md`, `skills/audit-account-block/references/profile-isolation-and-remediation.md`):
  - Strictly prohibits mutating `security default-keychain` and `security list-keychains -s` during CLI operations (`ag_run <profile> cli`, `{profile}-cli`). Resolves credentials directly via subshell environment (`HOME="$ag_home"`) and `~/Library/Preferences/com.apple.security.plist`, protecting macOS `sharingd` (AirDrop) and `identityservicesd` (Apple ID) from service interruption.
  - Shortens GUI IDE atomic launch window to 1.5 seconds with verification of host keychain restoration.
- **Rule Synchronization Across Ecosystem** (`rules/CRITICAL_RULES.md`, `.agents/rules/profile_isolation_rules.md`):
  - Adds Section 9.2 Zero CLI Keychain Mutation and Section 9.6 Hardware Fingerprint & Telemetry Decoupling to `rules/CRITICAL_RULES.md`.
  - Expands `profile-isolation-and-remediation.md` to "The 6 Core Isolation Rules" with dedicated guidelines for Anti-Sybil defense and Rogue Symlink elimination.

## 1.28.1 — 2026-11-10

Switches Antigravity profile pre-warming and scheduling to Claude 5.5 Sonnet (`claude-sonnet-5-5-low`), adds quick access "Argon Profiles" filter tag to Quota Dashboard, and cleans up redundant drawer content.

### Added

- **Argon Profiles Quick Access Filter Badge** (`skills/check-quota/resources/dashboard/quota_dashboard.html`):
  - Adds interactive quick access tag `• Argon Profiles` to the 2nd row of the Quota Dashboard alongside `Active Profiles`.
  - Enables 1-click filtering to display exclusively profiles with active Argon model support, toggling back to all profiles on second click.
  - Synchronizes filter state with the status dropdown (`#statusFilter`) and URL query parameters (`?status=ARGON`).

### Changed

- **Antigravity Profile Pre-Warming & Scheduled Activation to Claude 5.5** (`skills/refresh-session/resources/scripts/refresh_session.py`, `scripts/agy_quota.py`):
  - Replaces default Gemini model invocation (`agy -p ...`) with `claude-sonnet-5-5-low` in `ping_profile` and `execute_ping_profile`.
  - Automatically initializes and pre-warms the 5-hour rolling rate-limit window for Claude 5.5 / GPT models when running manual pings or daily scheduled daemons (`/refresh-session schedule`), preserving weekly Argon activation for entitled profiles.

### Removed

- **TypeScript Contract Spec Drawer** (`skills/check-quota/resources/dashboard/quota_dashboard.html`):
  - Removes redundant static contract drawer at the bottom of the Quota Dashboard for a cleaner, streamlined interface.

## 1.28.0 — 2026-11-10

Delivers the **3-Round Scope-Narrowing Review Convergence Funnel** (`Full -> Delta -> Blocker-Only`), **Quota-Aware Provider Priority (`Claude -> Codex -> Kiro -> Argon`)**, **4 Anti-Fix-Loop Prompt Strategies**, **Source-of-Truth Forward Alignment & 3 Circuit Breaker Halts**, **Top 3 Highest-Risk Findings Executive Report**, **3-Level Test Scope Pyramid**, **3-Layer Lifecycle Documentation Separation** (preventing Attention Dilution and Lost-in-the-Middle), and **Live Argon Quota & Unblocked Account Probing Fixes**.

### Added

- **3-Round Scope-Narrowing Convergence Funnel & Quota-Aware Provider Priority** (`skills/dev-implementation/resources/scripts/run_external_review.py`, `skills/principal-review/SKILL.md`, `skills/cross-model-review/SKILL.md`, `rules/CRITICAL_RULES.md`):
  - Enforces `MAX_REVIEW_ROUNDS = 3`: Round 1 runs Full Scope Audit (`Scope: full`); Round 2 narrows scope to Delta Verification (`prev_sha..curr_sha`, prohibiting new `Minor` findings on untouched files); Round 3 enters Strict Blocker-Only Convergence Mode (`Scope: convergence`). Attempting Round 4 without `--force` halts at pre-check (`[PRECONDITION BLOCKED] — Max review rounds (3) reached`, 0 credits used).
  - Adds `--auto-quota` and `select_provider_by_quota()` following priority `Claude -> Codex -> Kiro -> Argon` (`PROVIDER_PRIORITY = ("claude", "codex", "kiro", "agy")`) with combined thresholds:
    - **Claude & Codex**: `status == "ACTIVE"`, `5H Session >= 15%` (`0.15`), AND `7D Weekly > 2%` (`0.02`).
    - **Kiro (`kiro`)**: `status` starts with `"ACTIVE"`, `Monthly Credits >= 3%` (`0.03`), AND `remaining >= 15.0 credits`.
    - **Argon (`agy`)**: `status == "ACTIVE"` and `Argon Weekly >= 10%` (`0.10`) or `5H >= 15%` (`0.15`).
- **4 Anti-Fix-Loop Prompt Strategies & Cross-Round Shared Context Ledger** (`skills/dev-implementation/resources/scripts/run_external_review.py`, `skills/dev-implementation/references/external-review-prompt.md`, `skills/principal-review/references/principal-review-prompt.md`, `skills/principal-review/references/document-triage.md`, `skills/cross-model-review/references/review-triage.md`):
  - **Strategy 1 (Exhaustive Per-File Pass in Round 1)**: Instructs reviewers in Round 1 to report all `Critical` and `Important` issues within each inspected file up front, preventing piecemeal drip-feeding across rounds.
  - **Strategy 2 (Universal Anti-Ping-Pong Guardrail)**: Injects `### Cross-Provider Handoff & Anti-Ping-Pong Guardrail` in all Round $\ge 2$ runs (both single-model and mixed-model stateless sessions) alongside `### Earlier Rounds Shared Context Ledger (Cumulative Memory)`, prohibiting solution reversals unless an objective defect is introduced.
  - **Strategy 3 (Previously Fixed Locations Registry — `Verify-Then-Close`)**: Compiles all prior `fixed in <sha>` items into `### Previously Fixed Locations Registry (Verify-Then-Close)`, requiring silent closure (`PASS`) once resolved.
  - **Strategy 4 (Diff-Hunk Isolation on Fixed Files)**: Prohibits reporting pre-existing issues on untouched lines of previously fixed files; re-reporting is restricted strictly to `[INCOMPLETE_FIX]` or `[NEW_REGRESSION]` in `prev_sha..sha`.
- **Source-of-Truth Hierarchy (Forward Alignment), Top 3 Highest-Risk Findings Report & 3 Circuit Breaker Halts** (`skills/dev-implementation/resources/scripts/run_external_review.py`, `rules/CRITICAL_RULES.md`, `skills/principal-review/references/principal-review-rules.md`):
  - Enforces **Tier 1 (User-Approved Spec & HLD) > Tier 2 (`shared-contracts/`) > Tier 3 (Legacy `src/`)**: forbids proposing reversion of intentional HLD changes (e.g. `7 steps -> 5 steps`) back to stale contracts/code; mandates **Forward Alignment** (`shared-contracts/` sync + `Allowed files` expansion).
  - Emits `## Top 3 Highest-Risk Findings (Executive Report)` at the top of `run_external_review.py triage` with `Design Anchor` and `Proposed action` columns.
  - Implements `compute_auto_triage_gate()` with 3 hard circuit breakers:
    1. `CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)`: Immediate halt in any round when a `Critical`/`Important` finding impacts or conflicts with `shared-contracts/`.
    2. `CIRCUIT_BREAKER_HALT (FIX_LOOP)`: Immediate halt when a previously fixed file still fails in Round $N$.
    3. `CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL_REMAINING)`: Immediate halt when any `Critical` finding survives after 3 rounds (while Round 3 with `0 Critical` findings triggers `AUTO_PASS_FINAL_SWEEP`).
- **3-Level Test Scope Pyramid & Anti-Stub Gate 4 Enforcer** (`skills/dev-designer/SKILL.md`, `skills/dev-designer/references/verification-rows.md`, `skills/finishing-a-development-branch/SKILL.md`, `skills/dev-implementation/resources/scripts/audit_epic.py`):
  - Defines Level 1 (`Task-Scoped` `< 5s` per task), Level 2 (`Blast-Radius Scoped` `< 30s` in HLD `Integration results:` at Gate 4), and Level 3 (`Test All` full workspace suite executed once in `finishing-a-development-branch` before merging to `develop`).
  - Adds deterministic **Anti-Stub Enforcer** in `audit_epic.py` rejecting `_stub(`, `raise NotImplementedError`, and `# STUB` in `src/`.
- **Manual Re-Check Button & Real Model Inference for Blocked Accounts** (`scripts/agy_quota.py`, `skills/check-quota/resources/dashboard/quota_dashboard.html`):
  - Adds manual re-check button on blocked account cards with anti-bot jitter and live model inference verification (`d12415d`, `656f7cb`).

### Changed

- **3-Layer Lifecycle Documentation Separation (Anti-Attention-Dilution)** (`docs/lifecycles.en.md`, `docs/lifecycles.vi.md`, `skills/dev-lifecycle/SKILL.md`, `skills/principal-review/SKILL.md`, `skills/cross-model-review/SKILL.md`):
  - Slims runtime `SKILL.md` files to keep only operational sequences and gates while separating the `/dev-lifecycle` skills catalog, autonomous pipeline architecture, and 4 Anti-Fix-Loop strategies into `docs/lifecycles.{en,vi}.md` and on-demand `references/*.md` files.

### Fixed

- **Argon Availability & Circular Disabled Detection on Unblocked Accounts** (`scripts/agy_quota.py`):
  - Derives Argon availability strictly from live Google quota groups (`53b064e`) and removes circular disabled detection when probing unblocked accounts (`c2c405d`).

## 1.27.0 — 2026-11-09

Official release of **Kiro CLI Native Power Support**, **AI Quota Dashboard Header Overhaul**, **Claude Code Anthropic Live OAuth Usage Polling**, and **Profile Isolation & Ghost Provider Exclusion**.

### Added

- **Official Kiro CLI Native Power Support** (`plugin.json`, `README.md`, `scripts/release.sh`):
  - Adds Kiro CLI as the 4th official runtime supported by `ai-agent-tools` alongside Codex, Antigravity, and Claude Code.
  - Distributes the plugin as a native Kiro power installed directly via GitHub repo (`kiro-cli powers install https://github.com/DanhDue/ai-agent-tools.git`) or local checkout (`kiro-cli powers install .`).
  - Shares root `plugin.json` and unified steering instructions in `AGENTS.md` across all four runtimes without duplication or configuration drift.
  - Automates Kiro CLI power synchronization in `scripts/release.sh` on release publish.
- **AI Quota Dashboard Header Overhaul** (`skills/check-quota/resources/dashboard/quota_dashboard.html`, `scripts/agy_quota.py`):
  - Renames the dashboard from "Antigravity Quota Dashboard" to **AI Quota Dashboard** across page title, browser tab, and sync notifications to reflect multi-agent capabilities.
  - Promotes fixed system metrics (Live Server address `● Live Server (127.0.0.1:8765)` and Last Sync time `● Đồng bộ ...m trước`) up to Row 1 alongside the dashboard title for visual balance.
  - Strips redundant tags (`12 Active Profiles` and `% CÒN LẠI (REMAINING)`) from the title line.
  - Adds quick-click **`● Tất cả`** filter button (`statBtnAll`) at the beginning of Row 2 with glowing cyan active ring indicator (`ring-2 ring-sky-400 bg-sky-500/30`).
  - Streamlines Kiro CLI card: launches `kiro-cli` directly and removes inapplicable recurring scheduler / Argon activation buttons from the monthly credit pool.
- **Anthropic Live API Usage Polling for Claude Code** (`scripts/agy_quota.py`, `skills/check-quota/SKILL.md`):
  - Replaces stale offline JSON file inspection with live HTTP polling to Anthropic's OAuth API (`/v1/oauth/claude_cli/usage`).
  - Automatically loads access tokens from macOS Keychain (`Claude Code-credentials`) or `~/.claude.json`.
  - Accurately captures live token percentages, 5-hour rolling session reset countdowns, and 7-day rate limit statistics with automatic fallback to local cache.

### Fixed

- **Ghost Profile & AI Provider Conflict Prevention** (`scripts/agy_quota.py`):
  - Excludes provider names (`kiro`, `claude`, `codex`) in `get_all_profiles()`, preventing accidental or obsolete directories in `antigravity_homes/` (such as `antigravity_homes/kiro`) from registering as Antigravity profiles.
  - Adds strict safety guards in `format_profile_for_dashboard()` to guarantee AI Provider cards are never overwritten or marked as "Auth Needed" by profile enumeration scans.

## 1.26.3 — 2026-11-08

Integrates **Kiro CLI Quota Provider** (`check-quota kiro`), establishes **Local Profile Isolation & Remediation Rules** (preventing Attention Dilution / "Lost in the Middle" while protecting macOS host services and eliminating stale RAM process overwrites), delivers the **Dreamy Purple Theme & Mascot 👻** for Kiro, and adds **4-Category Account Filtering** in both the Web Dashboard and Terminal CLI.

### Added

- **Kiro CLI Quota Provider Integration** (`scripts/agy_quota.py`, `skills/check-quota/SKILL.md`, `tests/test_kiro_quota.py`):
  - Integrates `kiro-cli` as the 3rd AI Agent Provider alongside Claude Code and OpenAI Codex.
  - Automatically parses AWS CodeWhisperer `GetUsageLimits` tokens & Monthly Credits Pool (used, limit, remaining, countdown timer, model tier, and overages status).
  - Adds dedicated CLI commands: `check-quota kiro`, `check-quota all --providers`, and interactive quota cards.
  - Adds comprehensive unit test suite in `tests/test_kiro_quota.py` with 7 test cases covering parsing, color thresholds, offline fallback, and unauthenticated handling.
- **Local Profile Isolation & Anti-Contamination Rules** (`.agents/rules/profile_isolation_rules.md`, `skills/audit-account-block/references/profile-isolation-and-remediation.md`, `rules/CRITICAL_RULES.md`):
  - Implements localized, progressive-disclosure rule architecture to prevent Attention Dilution and "Lost in the Middle" during general engineering tasks.
  - Enforces **Pre-Remediation Process Fencing**: checks and terminates resident Antigravity IDE / agy processes (`pkill -9 -f antigravity_homes/<profile>`) before modifying `state.vscdb`, preventing Electron in-memory RAM from continuously overwriting database repairs.
  - Enforces **`signedOut` Token Elimination**: purges `antigravityUnifiedStateSync.oauthToken` from `ItemTable` in `state.vscdb` to prevent silent fallback to root/default identity.
  - Documents **Atomic Launch Window**: temporary 2.5s search-list promotion of profile keychain during launch with automated rollback to `login.keychain-db`, preserving macOS host daemons (AirDrop, Apple ID, Wi-Fi, browser sessions).
  - Outlaws unanchored shell wildcards (`antigravity)` $\rightarrow$ `*antigravity*) ;;`) to protect `.gemini/antigravity*` physical directories from accidental symlinking.
- **Dreamy Purple Theme & Mascot 👻 for Kiro** (`skills/check-quota/resources/dashboard/quota_dashboard.html`, `scripts/agy_quota.py`):
  - Dresses Kiro CLI in a dreamy purple theme (`#c084fc`, `text-purple-300`, glow effects) with Kiro's cute ghost mascot 👻 in title, badges (`👻 KIRO STUDENT`, `AI PROVIDER`), and monthly credits pool bar.
  - Synchronizes purple ANSI styling and ghost icon across terminal CLI outputs.
- **4-Category Account Filtering in Dashboard & CLI** (`skills/check-quota/resources/dashboard/quota_dashboard.html`, `scripts/agy_quota.py`):
  - Categorizes all 26 accounts into 4 distinct groups: `3 Providers` (Claude, Codex, Kiro), `12 Active Profiles`, `4 Needed Login Profiles`, and `7 Blocked Profiles`.
  - Streamlines header statistics badges to clean, concise counts without redundant name listings.
  - Adds matching CLI filtering flags: `check-quota all --providers`, `--active`, `--login`, `--blocked`.

### Fixed

- **Profile Identity Bleed & Keychain Parity Remediation** (`scripts/remediate_profiles.py`, `~/.zshrc`):
  - Upgrades `remediate_profiles.py` with automated process termination before database writes, Keychain-to-DB email parity reconciliation, and `signedOut` token purging across all 23 profiles.
  - Corrects rogue symlink parsing in `.zshrc` preventing internal agent runtime state bleeding into root.

## 1.26.2 — 2026-11-07

Ships **Detached Background Daemon Mode** for `check-quota --ui`, **Automated Argon 7D Activation with Reset Guard**, **Anti-Bot Jitter Pacing** across multi-model pings, resilient JSON cache persistence in `quota_dashboard.html`, and a comprehensive unit test suite in `tests/test_agy_quota.py`.

### Added

- **Detached Background Daemon Mode for Quota Web Server** (`scripts/agy_quota.py`, `skills/check-quota/SKILL.md`):
  - Upgrades `check-quota --ui` / `agy-quota ui` to spawn a detached background server (`start_new_session=True`, PID tracking in `/tmp/agy_quota_server.pid`, logs in `/tmp/agy_quota_server.log`), freeing the terminal immediately (<0.2s) so developers can safely close the terminal without terminating the live dashboard.
  - Adds `check-quota --stop` to cleanly kill daemon processes and release port 8765, and `check-quota --status` to inspect active PID, URL, and logs.
  - Adds `--foreground` / `-f` flag for direct terminal logging during debugging.
  - Hardens `log_message` and `send_json` against `BrokenPipeError` to ensure terminal disconnects never crash request handlers.
- **Automated Argon 7D Weekly Activation & Reset Guard** (`scripts/agy_quota.py`):
  - Automatically identifies whether a profile has Argon enabled (`hasArgon: true`) and its weekly quota is at max 7D (`fraction >= 0.999` and weekly timer not yet locked in).
  - Automatically dispatches a lightweight 1-token prompt to `--model gemini-4-argon-low` to start the 7-day rolling countdown at the beginning of the week.
  - Adds reset-time guard preventing Argon pings when reset is under 7 hours (`is_argon_near_reset`) or when Argon is already actively counting down, preserving valuable weekly quota.
- **Randomized Humanized Jitter & Anti-Bot Protection** (`scripts/agy_quota.py`):
  - Enforces randomized sleep jitter (1.8s – 3.5s) between consecutive Gemini and Argon CLI turns.
  - Enforces distinct prompt selection from `NATURAL_PROMPTS` between calls to simulate natural human pacing and prevent Google WAF / anti-abuse 429 rate limits and Terms of Service suspensions.
- **Unit Test Suite for Quota Daemon & Rules** (`tests/test_agy_quota.py`):
  - Adds 9 unit test cases covering daemon readiness, PID parsing, pipe resilience, Argon max 7D pinging, <7h reset skip guard, and jitter duration.

### Fixed

- **Resilient JSON Dashboard Extraction & Persistence** (`scripts/agy_quota.py`):
  - Replaces first-semicolon substring slicing in `load_cached_profiles()` and `update_cached_profile()` with block-boundary matching (`\n};`), preventing corruption and truncation of `quota_dashboard.html` during atomic cache writes.

## 1.26.1 — 2026-11-07

Documents sticky `.devtool/review_config.json` loading across `principal-review`, `cross-model-review`, and `dev-lifecycle`, and upgrades `load_review_config()` in `run_external_review.py` to automatically backfill newly added `DEFAULT_REVIEW_CONFIG` providers (such as `kiro`) onto untracked local `.devtool/review_config.json` files on disk.

### Changed

- **Sticky Provider Config Loading & Auto-Backfill** (`skills/principal-review/SKILL.md`, `skills/cross-model-review/SKILL.md`, `skills/dev-lifecycle/references/principal-review.md`, `skills/dev-implementation/resources/scripts/run_external_review.py`):
  - Explicitly instructs agents in `principal-review` and `cross-model-review` to read `.devtool/review_config.json` before prompting for a reviewer CLI so `last_used_provider` and per-provider `model` + `thinking_level` (`claude`, `codex`, `agy`, `kiro`, `ollama`) are surfaced to the developer.
  - Updates `load_review_config()` in `run_external_review.py` to detect missing default providers in existing untracked `.devtool/review_config.json` files and atomically persist the merged provider map back to disk.

## 1.26.0 — 2026-11-07

Adds **Kiro CLI (`--cli kiro`)** as a first-class external reviewer across `principal-review`, `cross-model-review`, and `run_external_review.py`, establishes the **3-Tier Epic Documentation Architecture ("Prompt to Maintain" HLD vs Exhaustive Edge-Case BDD vs Self-Contained Task SSOT)** to reduce LLM token bloat while maximizing edge-case coverage, and completes `bin/d3nexus` subcommand & Gate Approval Ledger wiring across `/dev-lifecycle`.

### Added

- **Kiro CLI External Reviewer Support** (`skills/dev-implementation/resources/scripts/run_external_review.py`, `skills/principal-review/`, `skills/cross-model-review/`, `skills/dev-lifecycle/`, `rules/CRITICAL_RULES.md`):
  - Adds `--cli kiro` (`kiro-cli` / `kiro`) to `run_external_review.py` (`DEFAULT_REVIEW_CONFIG["providers"]["kiro"] = {"model": "claude-opus-5.5", "thinking_level": "high"}`), invoking `kiro-cli chat --no-interactive --trust-all-tools --wrap never --effort <effort> --model <model>`.
  - Automatically forwards `HOME=$REAL_HOME` when executing `kiro-cli` from inside an isolated Antigravity profile (`/antigravity_homes/<profile>`) so Kiro accesses the host macOS Keychain Builder ID session cleanly.
- **Complete `bin/d3nexus` Subcommand & Gate Ledger Wiring** (`bin/d3nexus`, `skills/dev-brainstorming/`, `skills/dev-implementation/`):
  - Adds `audit-epic`, `check-bdd`, `check-impact`, `integrate`, `package-epic`, `quality-check`, and `run-external-review` subcommands to `bin/d3nexus`.
  - Wires `resume_context.py --gate 1`, `--gate 4`, and `--gate 5` into `dev-brainstorming` and `dev-implementation` so all 5 lifecycle gates are recorded deterministically in `.devtool/GATE_LEDGER.md`.

### Changed

- **3-Tier Epic Documentation Separation ("Prompt to Maintain" vs LLM Execution SSOT)** (`skills/dev-designer/SKILL.md`, `skills/dev-implementation/SKILL.md`, `skills/dev-lifecycle/SKILL.md`):
  - **Human-Facing HLD (`<epic_name>.{en,vi}.md`)**: Redesigned as a concise System Overview & `Feature Maintenance Map ("Prompt to Maintain" Index)` mapping capabilities to canonical source entry points, core invariants, and troubleshooting hooks; keeps 1 mandatory High-Level Architecture diagram and makes Sequence Diagrams conditional on multi-actor/async flows (dropping redundant Use Case flowcharts and embedded Gherkin duplicates).
  - **Exhaustive Edge-Case & Exception BDD Suite (`bdd_scenarios.{en,vi}.md`)**: Dedicated exclusively to adversarial boundary testing across the 5 dimensions, prioritizing malformed inputs (`EC`), invalid state transitions (`ST`), concurrency/race conditions (`AR`), and fault injection with atomic rollback invariants (`FR`).
  - **Strict Bounded Context in `dev-implementation` & Single-Pass Readiness Check**: Phase 0 loads only orchestration metadata (`handoff.md`, HLD Maintenance Map & Integration Test Plan, and task headers), while Phase 2 loads one self-contained `task_*.md` SSOT at a time; Step 3 of `dev-designer` runs single-pass `check_epic_readiness.py` and Phase 2 Step 7 skips redundant per-task rebase when local `develop` has not moved.

## 1.25.0 — 2026-11-07

Delivers the **Contract & Authoring Ergonomics**, **Execution & Verification Infrastructure**, and **Multi-Epic Orchestration & Governance** epics alongside **Account Block Security Auditing (`audit-account-block`)**, **Multi-Profile OS & IPC Boundary Hardening (Rule 9)**, **Automated Gate 2 Handoff & Post-Review Quality Gates**, **Worktree-Aware IDE Theme & Title Synchronization**, **Scope-Aware `NOT_APPLICABLE` UI Audits**, and **Parallel + Two-Tier Cached `scripts/verify.sh`**.

### Added

- **Contract & Authoring Ergonomics** (`bin/d3nexus`, `skills/dev-implementation/`):
  - Ships portable `bin/d3nexus` CLI with zero-setup runtime dispatch across `check-task-contract`, `check-epic-readiness`, `sync-task-status`, `run-task-checks`, `package-epic`, `audit-epic`, `run-external-review`, and `resume-context`.
  - Adds `Evidence Files` task contract section, single-source task rendering (`render_epic_tasks.py`), shift-left R2/R3 parity checks, and verification row grammar diagnostics.
- **Execution & Verification Infrastructure** (`skills/dev-implementation/resources/scripts/`):
  - Adds task text replay engine (`replay_task_text.py`), static anchor verification against `HEAD`, and `MEASURE` phase execution.
  - Adds failure-set baseline recording (`record_failure_baseline.py`) and regression comparison CLI (`compare_failure_sets.py`).
  - Enhances `bootstrap_worktree.sh` with polyglot dependency detection (`uv sync`, `npm`, `cargo`, `flutter`), automatic `.vscode/settings.json` and `.env*` seeding from `REPO_ROOT`, and immediate window title synchronization.
- **Multi-Epic Orchestration & Governance** (`skills/dev-implementation/resources/scripts/`, `scripts/resume_context.py`):
  - Adds inter-epic `Depends On` declarations, readiness dependency resolution, and prerequisite task replay across queued epics.
  - Adds conflict-aware concurrent epic backlog management (`promote_epic_tasks.py`) and bulk task promotion with file-overlap inspection.
  - Adds `package_epic.py --revise` workflow and HLD `Spec Errata` contract for in-place packaged epic revisions without silent handoff overwrites.
  - Adds structured Gate Approval Ledger in `scripts/resume_context.py` (`--gate`, `--status`, `--notes`).
- **Account Block Auditing & Multi-Profile OS Safety** (`skills/audit-account-block/`, `rules/CRITICAL_RULES.md`, `scripts/agy_quota.py`):
  - Adds `d3nexus:audit-account-block` skill to audit Antigravity profiles for cloned machine IDs, cross-account trajectory leaks, and 403 ToS suspension risks.
  - Codifies Rule 9 in `rules/CRITICAL_RULES.md` enforcing `.zshrc` backup/syntax verification, host macOS default keychain protection, subshell-scoped profile environments, shared toolchain symlinks, and parent IPC handle stripping in `ag_run`.
  - Upgrades `quota_dashboard.html` and `scripts/agy_quota.py` with live OpenAI usage API, Claude/Codex hashed session tracking, 30-minute init refresh throttling, and schedule auto-expiration.
- **Gate 4 Active Execution Lease & Receipt** (`verify_polyglot_registry.py`, `integrate_branch.py`):
  - Writes `.gate4_active.lease` during active polyglot Gate 4 execution and `gate4_receipt.json` upon completion; `integrate_branch.py` refuses branch landing while a Gate 4 run is still in progress.

### Changed

- **Automated Gate 2 Packaging & Post-Review Quality Gates** (`skills/dev-designer/`, `skills/dev-lifecycle/`, `skills/dev-implementation/`, `skills/principal-review/`, `skills/cross-model-review/`, `rules/CRITICAL_RULES.md`):
  - Automatically runs `package_epic.py` and `/save-context` (`--gate 2`, `--state`, `--emit-prompt`) upon Gate 2 approval and presents a single unified Handoff Choice (`/principal-review` vs `/dev-implementation` vs `Done`).
  - Automatically executes local mechanical quality gates (`Phase 4 / Gate 4` in Stage 3; `package_epic.py --revise` + `/save-context` in Stage 2) immediately after developer-approved review triage fixes are committed, while preserving the mandatory human Triage decision checkpoint.
- **Scope-Aware UI Quality Checks & Impact Analysis** (`audit_ui_state_and_styles.py`, `validate_web_quality.py`, `check_code_impact.py`, `*-quality-check/SKILL.md`):
  - Short-circuits `ui_review` with `status: "NOT_APPLICABLE"` (`code: "scope_unmodified"`) when `git diff --name-only <base_ref>...HEAD` modifies zero UI files.
  - Upgrades `check_code_impact.py` to discover `tests/**/test_<stem>.py`, parse Python `coverage.json`, and report 3 distinct states (`MEASURED`, `TESTS_PRESENT_NO_REPORT`, `NO_TESTS_FOUND`).
- **Worktree-Aware IDE Theme & Context Reporting** (`scripts/resume_context.py`):
  - Resolves the primary repository root (`resolve_primary_repo_root`) when running inside `.worktrees/<epic_dir>` so `REPO_SIGNATURES` (icon `🔴/🟢/🔵/🟠` and persistent title/status bar colors) are always preserved and synced to both primary repo and worktree `.vscode/settings.json`.
  - Separates base-branch progress, worktree-branch progress, and uncommitted dirty file counts in `scan_active_tasks`.
- **Parallel & Cached Verification Runner** (`scripts/verify.sh`):
  - Replaces `root.rglob("*")` in Section 8 with `git ls-files`, combines Sections 1 & 1b into a single Python invocation, runs all 39 `unittest` and `pytest` suites in parallel via `ThreadPoolExecutor` (Longest-Job-First scheduling), and adds worktree-safe 2-tier content-hash caching (`FULL_HASH:CODE_HASH` in `$GIT_DIR_PATH/.verify_tests_tree_cache` with `--full` override), cutting full verification from ~151s to ~32s and cached runs to ~1s.

---

## 1.24.0 — 2026-11-05

Introduces the Web Quality Assurance Provider and Integration Quality Gate, delivers Playwright zero-console-and-layout-defect watchdog fixtures for TypeScript and Python, adds in-place Vanilla JavaScript JSDoc type-checking, implements Polyglot Gate 4 registry fan-out, embeds anti-rationalization doubt-driven workflow rules, adds automated manual smoke checklist generation, introduces component UI state and styling audits, and supports worktree-isolated window title synchronization with zero-context tool exemptions.

### Added

- **Web Quality Assurance Provider & Contract** (`skills/web-quality-check/`, `skills/quality_check/`):
  - Adds `d3nexus:web-quality-check` skill implementing Provider Result Contract v1 for Astro TypeScript and Vanilla JavaScript projects.
  - Adds `skills/web-quality-check/resources/scripts/validate_web_quality.py` to validate web quality configurations, run platform capabilities, verify genuine XML test results (`build/test-results/`), enforce execution freshness against Git HEAD, and ensure watchdog attachment evidence.
  - Adds `skills/web-quality-check/resources/scripts/run_playwright_harness.py` for headless browser test execution and artifact capture.
  - Defines web quality capabilities (`type_check`, `lint`, `test_unit`, `test_e2e`, `ui_review`, `contracts`) and standard profiles (`pr`, `epic`, `release`, `scheduled`).
- **Playwright Zero-Console-And-Layout-Defect Watchdog & Fixtures** (`skills/web-quality-check/resources/templates/`):
  - Delivers `playwright-zero-error.fixture.ts` and `playwright_zero_error.py` test fixtures for TypeScript and Python environments.
  - Implements 4-tier watchdog protection: console error interceptor (`console.error`, unhandled exceptions), 404 network failure trap (static assets, stylesheets, fonts), visual layout defect checker (`assertVisualIntegrity` inspecting unstyled defaults and CSS rule cascade), and consecutive duplicate text / DOM state leak detector.
  - Adds accessibility and visibility clipping filters to prevent false positives on hidden or offscreen elements.
- **Vanilla JS JSDoc Type-Checking Engine** (`skills/web-quality-check/resources/scripts/check_vanilla_js.py`):
  - Provides in-place static type checking for Vanilla JavaScript files using TypeScript compiler (`tsc --project jsconfig.json --noEmit`) without migrating to `.ts`.
  - Scaffolds `jsconfig.json` template (`skills/web-quality-check/resources/templates/jsconfig.template.json`) with `checkJs: true`, DOM lib types, and strict parameter inspection.
- **Polyglot Gate 4 Registry & Multi-Provider Fan-Out** (`skills/quality_check/resources/scripts/verify_polyglot_registry.py`):
  - Implements concurrent fan-out and dispatch across multiple registered providers in `.agents/quality/check_quality.json`.
  - Adds `--execute` runner flag for end-to-end multi-provider quality gate runs.
  - Enforces repository SHA binding, Git HEAD verification, and rejects stale evidence or SHA drift.
  - Scaffolds polyglot templates (`polyglot-check-quality.template.json` and `web-quality.template.json`) in `skills/setup_quality_check/`.
- **UI State & Styles Audit Engine** (`skills/web-quality-check/resources/scripts/audit_ui_state_and_styles.py`):
  - Implements static and AST analysis of CSS and styling declarations across HTML, Astro, and CSS files.
  - Detects component-scoped style definitions, inline CSS attributes, and visual styling adherence.
  - Includes worktree path filtering, git base diff cache-busting, and strict word boundary matching.
- **Automated Manual Smoke Checklist Generator** (`skills/dev-implementation/resources/scripts/generate_smoke_checklist.py`):
  - Generates a concise 3-5 step `manual_smoke_checklist.md` upon epic completion, targeting extracted CLI and script entrypoints.
  - Drastically compresses manual verification time for human architects from 30 minutes to 2 minutes.
- **Anti-Rationalization & Doubt-Driven Workflow Rules** (`skills/test-driven-development/SKILL.md`, `skills/dev-implementation/SKILL.md`):
  - Codifies strict Anti-Rationalization Tables banning test fakery, trivial unit mocks for Tier C integration tests, and ungrounded completion claims.
  - Requires genuine integration test execution, real DOM logic assertions, and evidence-backed triage.
- **Self-Verification Quality Manifest for `ai-agent-tools`** (`.agents/quality/check_quality.json`, `.agents/quality/python-quality.json`):
  - Registers `agent-tools-python` quality provider executing `ruff format`, `ruff check`, `mypy`, `pytest tests`, and `verify.sh`.
- **Worktree-Aware Window Title Sync & Fast-Execution Exemption** (`scripts/resume_context.py`, `rules/CRITICAL_RULES.md`):
  - Updates `sync_window_title` to detect git worktree paths and isolate window title updates to current worktree context, preventing clobbering primary repository titles.
  - Adds Section 8.1 Zero-Context and Fast-Execution Exemption in `CRITICAL_RULES.md` for routine operational commands (`/refresh-session`, `/setup_keybindings`, git status/diff inspections).

### Changed

- **Scenario Runner Constraints & Provenance Verification** (`skills/dev-implementation/resources/scripts/result_reports.py`):
  - Recognizes compiler and audit workflow integration patterns in test report summaries.
  - Extracts explicit Tier tags from scenario metadata and enforces positive integration evidence.
  - Extracts Dart test URL provenance and enforces classname runner provenance for Tier C integration verification.
- **Quality Check Provider Acceptance** (`skills/quality_check/resources/scripts/test_quality_provider_acceptance.py`):
  - Updated to test multi-provider acceptance and contract compatibility across polyglot architectures.

---

## 1.23.0 — 2026-11-04

Introduces visual multi-epic workspace synchronization and persistent color customization, adds dynamic SQLite account & email ID extraction across 19 Antigravity profiles, guarantees multi-profile GUI isolation without cross-account title contamination, hardens Python 3.9 compatibility across all lifecycle tools and test suites, and publishes bilingual architecture specifications and implementation plans.

### Added

- **Visual Multi-Epic Workspace Synchronization Engine** (`scripts/resume_context.py`):
  - Adds `sync_window_title` with support for `--sync-title`, `--stage`, and `--profile` CLI options.
  - Implements repository color signatures: 🔴 `[LYRICS-SYNC]` (`#7f1d1d`), 🟢 `[D3NEXUS]` (`#065f46`), 🔵 `[NEXUS]` (`#0d47a1`), and 🟠 `[AGENT-TOOLS]` (`#b45309`).
  - Enforces persistent inactive bar parity: synchronizes `titleBar.inactiveBackground` and `statusBar.inactiveBackground` to match active theme backgrounds, eliminating IDE dimming when windows lose focus.
  - Formats window titles dynamically: `"<ICON> [<REPO_NAME>] [@<account_id>] <Vietnamese Epic Name> - <Stage / Task>"`.
  - Integrates Vietnamese Epic titles parsed from `.devtool/epic/<slug>/*.vi.md` H1 headers.
- **Dynamic SQLite Account & Email ID Extraction** (`scripts/resume_context.py`):
  - Adds `extract_email_id_from_profile` inspecting `state.vscdb` (`google.google-antigravity` onboarding storage) in read-only URI mode (`file:...mode=ro`).
  - Implements 4-tier account resolution precedence: CLI/environment override -> active process inspection (`ps -eo command`) -> `workspaceStorage` MRU timestamp matching -> `HOME` directory fallback.
  - Supports all 19 Antigravity profiles seamlessly (`brother`, `buivantrong8901`, `d3molt`, `daddy`, `danhdue`, `duedd`, `duvthinh403`, `hau`, `hoangcongtam690`, `khe`, `mau`, `molt`, `mommy`, `ngocanh000690`, `nguyenhieu000690`, `peter`, `phungthuy8901`, `tess`, `trananh`).
  - Adds comprehensive unit test `test_extract_email_id_from_profile` in `scripts/test_resume_context.py`.
- **Multi-Profile GUI Isolation & Rule Governance** (`rules/CRITICAL_RULES.md`):
  - Establishes Section 8.4 in `CRITICAL_RULES.md` mandating window title synchronization, active/inactive bar parity, and repository color signatures.
  - Separates personal identity (`User/settings.json`) from workspace invariants (`.vscode/settings.json`), preventing cross-account title leakage when opening repositories directly from Antigravity IDE GUI (`File -> Open Folder`).
  - Updates template settings in `templates/.vscode/settings.json` and canonical rule template `templates/.agents/rules/window_title_sync.md`.
- **Bilingual Specifications & Plans** (`docs/superpowers/`):
  - Publishes full bilingual High-Level Design (HLD) specifications: `docs/superpowers/specs/2026-11-04-visual-multi-epic-workspace-sync-design.en.md` and `docs/superpowers/specs/2026-11-04-visual-multi-epic-workspace-sync-design.vi.md`.
  - Publishes full bilingual implementation plans: `docs/superpowers/plans/2026-11-04-visual-multi-epic-workspace-sync-plan.en.md` and `docs/superpowers/plans/2026-11-04-visual-multi-epic-workspace-sync-plan.vi.md`.

### Changed

- **Python 3.9 Compatibility Hardening**:
  - Adds `from __future__ import annotations` across 29 test and CLI tool scripts to enable PEP 604 type unions (`type | None`) on macOS default Python 3.9.6.
  - Adds backward-compatible UTC timezone fallbacks (`timezone.utc`) in `sync_task_status.py`, `run_task_checks.py`, `run_external_review.py`, and `sync_contracts.py`.
  - Hardens symlink loop detection in `sync_contracts.py` to catch `RuntimeError` raised by Python 3.9 `Path.resolve()`.
  - Resolves `socket.timeout` exception inheritance in `local_review.py` for Python 3.9.
  - Replaces `itertools.pairwise` with `zip(chats, chats[1:])` in `test_local_review.py`.

---

## 1.22.0 — 2026-11-03

Introduces contract diff gating across multi-repo Hub/Satellite topologies, adds diff-check engine and contract map validation to sync-shared-contracts, aligns quality check schemas across all 5 platforms, and publishes bilingual shared contracts quick-guides.

### Added

- **Contract Diff-Check Engine** (`skills/sync-shared-contracts/resources/scripts/sync_contracts.py`):
  - Adds `diff-check` subcommand with `--contract-map`, `--base-ref`, `--hub-root`, `--format` (`text` / `json`), and `--strict` options.
  - Implements contract map schema validation (`.agents/contracts/contract_map.json`) with strict rule semantics and path safety checks.
  - Implements glob pattern matching (`rules[].include` and `exclude`) to detect modifications in contract-bound source files.
  - Resolves multi-domain Hub topologies and validates satellite outbound symlinks.
  - Enforces base-ref resolution precedence (CLI `--base-ref`, merge-base against upstream, `origin/develop`, `origin/main`, and `HEAD~1` fallback).
  - Enforces gap waiver proof tracking: verifies whether contract drifts or contract-bound code modifications are documented with valid active RFC/Gap references in `gaps_and_rfcs.md`.
  - Integrates interactive and programmatic contract synchronization workflows (`check`, `brief`, `ack`, `diff-check`).
- **Standardized `contract_diff` Quality Provider Schemas** (`skills/*-quality-check/resources/schemas/`):
  - Aligns and expands schema definitions across all 5 quality check platforms: Android (`android-quality.schema.json`), Flutter (`flutter-quality.schema.json`), iOS (`ios-quality.schema.json`), Python (`python-quality.schema.json`), and Rust (`rust-quality.schema.json`).
  - Scaffolds contract diff capability placeholders and validation in quality provider test suites.
- **Contract Map Template** (`skills/setup-shared-contracts/resources/templates/contract_map.json.tmpl`): Adds canonical starter template for repo-level contract mapping.
- **Bilingual Shared Contracts Quick Guides** (`docs/shared-contracts-quick-guide.en.md`, `docs/shared-contracts-quick-guide.vi.md`): Detailed 626-line quick-lookup guides covering Hub & Satellite topologies, Canonical Contract Triad (`api_contract.md`, `architecture_and_flow.md`, `gaps_and_rfcs.md`), symlink configuration, drift detection (`diff-check`), gap lifecycles, and troubleshooting.
- **Expanded Contract & Lifecycle Unit Tests** (`skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py`, `scripts/test_lifecycle_document_contract.py`): Adds 958 lines of unit tests covering contract map validation, glob patterns, base ref resolution, gap waivers, satellite quoting, and multi-domain hub topologies, plus contract diff gate assertions.

### Changed

- **Lifecycle Skills Integration** (`skills/dev-brainstorming/SKILL.md`, `skills/dev-designer/SKILL.md`, `skills/sync-shared-contracts/SKILL.md`, `skills/setup-shared-contracts/SKILL.md`):
  - Updates `dev-brainstorming` and `dev-designer` to enforce contract diff gating and contract-first sequencing (`task_01`).
  - Updates `sync-shared-contracts` documentation with full `diff-check` CLI options, output formats, and CI integration.
  - Refreshes capability contract reference specifications for Python and Rust.

---

## 1.21.0 — 2026-11-01

Adds a 30-second default safety delay buffer (offset) to scheduled pre-warming daemons in the refresh-session engine to guarantee complete cloud rate-limit rollover, updates CLI flags, and synchronizes bilingual quick-guides.

### Added

- **Safety Delay Buffer for Scheduled Daemons** (`skills/refresh-session/resources/scripts/refresh_session.py`):
  - Adds `--delay` and `--offset` options to `refresh-session schedule`.
  - Sets default delay buffer to 30 seconds for scheduled OS daemons (`--delay 30`), ensuring background pings wake at the reset minute (e.g. `05:00:00`) but sleep 30 seconds to execute safely at `05:00:30`, absorbing any cloud rate-limit worker clock skew or delayed quota bucket replenishment.
  - Keeps on-demand manual pings immediate (`--delay 0`) for zero-latency manual refreshes.
- **Delay Buffer Invariants & Unit Tests** (`skills/refresh-session/resources/scripts/test_refresh_session.py`): Adds 4 new unit tests verifying delay argument defaults (0 for ping, 30 for schedule), custom delay overrides, launchd plist argument generation with delay, and delay sleep execution (31 total unit tests).

### Changed

- **Native OS Daemon Integration** (`skills/refresh-session/resources/scripts/refresh_session.py`): Injects `--delay <sec>` into macOS launchd agent plists and Linux crontab commands, and displays delay buffer configuration in daemon status reports (`• Delay buffer: 30s`).
- **Bilingual Quick Guides & Skill Documentation** (`skills/refresh-session/SKILL.md`, `docs/refresh-session-quick-guide.en.md`, `docs/refresh-session-quick-guide.vi.md`): Documents the 30-second safety delay buffer across natural language examples, cheat-sheet command tables, and underlying architecture sections.

---

## 1.20.0 — 2026-11-01

Adds daily scheduling automation (Shift-Left Quota Staggering) to the refresh-session engine via macOS launchd and Linux crontab daemons, flexible time parsing, and comprehensive bilingual quick guides.

### Added

- **Daily Scheduled Session Pre-Warming Engine** (`skills/refresh-session/resources/scripts/refresh_session.py`): Adds `schedule` subcommand supporting `--time`, `--target`, `--status`, `--uninstall` (`--remove`), and `--json`. Allows developers to schedule pre-warming daemons at custom hours (e.g. `05:00`, `5h`, `6am`) so rolling 5-hour quota windows reset ahead of deep work hours.
- **Flexible Natural Time Parser** (`skills/refresh-session/resources/scripts/refresh_session.py`): Parses standard 24-hour time (`05:00`, `14:30`), short hour (`5h`, `6h`, `5`, `6`), and 12-hour AM/PM (`5am`, `5:30am`, `6pm`, `12pm`) formats into `(hour, minute)` with robust validation.
- **Native OS Daemon Management** (`skills/refresh-session/resources/scripts/refresh_session.py`):
  - macOS: Generates launchd agent plist (`~/Library/LaunchAgents/com.d3nexus.refresh-session.plist`) with absolute paths and injected `PATH` environment, and controls lifecycle via `launchctl load`/`unload`.
  - Linux: Automates user crontab entries with idempotent comment block delimiters.
- **Bilingual Refresh-Session Quick-Guides** (`docs/refresh-session-quick-guide.en.md`, `docs/refresh-session-quick-guide.vi.md`): Detailed quick-lookup cheat sheets covering all chat and CLI commands, Shift-Left Quota Staggering strategy, launchd troubleshooting, and logs inspection.
- **Expanded Scheduling Unit Tests** (`skills/refresh-session/resources/scripts/test_refresh_session.py`): Adds 14 unit tests covering 24h, short hour, and AM/PM time parsing, plist generation, daemon install/status/uninstall workflows, and schedule CLI argument parsing (27 total unit tests).

### Changed

- **`refresh-session` Skill Documentation** (`skills/refresh-session/SKILL.md`): Documents natural language scheduling triggers, daily daemon configuration commands, flexible time format examples, and links to the bilingual quick guides while preserving 100% backward compatibility for on-demand pings.

---

## 1.19.0 — 2026-11-01

Adds the refresh-session skill and engine for pre-warming 5-hour rolling session windows with minimum token consumption and zero skill initialization, formalizes review triage standardization and sticky review preferences, and strengthens context memory and task observer resilience.

### Added

- **`refresh-session` skill and engine** (`skills/refresh-session/SKILL.md`, `skills/refresh-session/resources/scripts/refresh_session.py`, `skills/refresh-session/resources/scripts/test_refresh_session.py`): Pings Claude Code CLI (`claude`) and OpenAI Codex CLI (`codex`) inside an ephemeral isolated sandbox to pre-warm or refresh rolling 5-hour quota windows with near-zero tokens (~50 tokens on Claude, 1,645 tokens on Codex) and zero skill/plugin/MCP initialization.
- **Release Verification Harness Section 16** (`scripts/verify.sh`): Adds automated Section 16 verifying the `refresh-session` CLI engine contracts, sandboxed temporary directory execution, isolation flags, and unit test suite.

### Changed

- **Review Triage Standardization & Sticky Preferences** (`skills/dev-implementation/resources/scripts/run_external_review.py`, `skills/dev-implementation/resources/scripts/test_run_external_review.py`): Enforces a unified 4-bullet triage header (`Candidate SHA`, `Reviewer`, `Thinking Level`, `Verdict`), persists sticky per-provider reviewer preferences in `.devtool/review_config.json`, implements dynamic Claude `--effort` / `--thinking` flag probing, and embeds senior 5-layer reviewer verification instructions.
- **Context Memory & Task Observer Resilience** (`scripts/resume_context.py`, `skills/task-observer/SKILL.md`): Ignores volatile Tier 2 runtime state files in status checks, fixes nested repository `.devtool` path resolution, and guards zsh session-start glob expressions against `no matches found` errors.

---

## 1.18.0 — 2026-10-31

Reminds brainstorming sessions about shared-contract drift and lets Rust quality manifests call plugin scripts without machine-specific paths.

### Added

- **`{skills_dir}` placeholder** (`skills/rust-quality-check/SKILL.md`, `skills/rust-quality-check/references/rust-capability-contract.md`): Capability commands may start an argument with `{skills_dir}`, which the provider resolves to the installed plugin's `skills/` directory.

### Changed

- **Contract reminder in brainstorming** (`skills/dev-brainstorming/SKILL.md`): When `shared-contracts/` exists, run the read-only `check` and `brief` and record shared-contract impact in the spec. Never `ack` during brainstorming.

---

## 1.17.0 — 2026-10-31

Adds the Tri-Role Context Memory Quick-Guide, robust multi-line array parsing and metafied zsh history decoding in `--sync-zshrc`, automatic sibling workspace repository context harvesting in `resume_context.py`, and external review runner hardening across Antigravity and Claude CLIs.

### Added

- **Tri-Role Context Memory Quick-Guide** (`docs/context-memory-quick-guide.en.md`, `docs/context-memory-quick-guide.vi.md`): Comprehensive bilingual quick-guide detailing the Tri-Role operating model (Role 2.1 Human Architect, Role 2.2 AI Assistant, Role 2.3 AI Programmer), a 10-second command cheat-sheet, and 5 step-by-step workflow scenario playbooks (Principal Review, AI Programmer task execution, Cross-Model Review, Independent Technical Discussion, and Interrupted Session Resume).
- **Updated Lifecycle State Diagrams** (`docs/lifecycles.en.md`, `docs/lifecycles.vi.md`): Synchronized Mermaid lifecycle and resume diagrams annotated with Tri-Role governance personas and context restoration checkpoints.
- **Sibling Workspace Repository Auto-Harvest** (`scripts/resume_context.py`, `docs/architecture/resume_context.py`): Automatically discovers and scans sibling repositories (`ai-agent-tools`, `D3Nexus`, `lyrics-sync`, `nexus`) when executed from within any individual repository directory, displaying Git working tree status across all repos, open contract RFCs in `D3Nexus/shared-contracts/*/gaps_and_rfcs.md`, and active Kanban tasks.

### Changed

- **Multi-Line Array & Metafied Byte History Sync** (`scripts/resume_context.py`, `docs/architecture/resume_context.py`): Hardens `update_zshrc_sync_items` to cleanly parse multi-line `sync_items=(...)` arrays containing comment lines (`# ...`), and decodes `.zsh_history` with `errors="replace"` to handle non-UTF-8 metafied bytes (`0x83`) on macOS.
- **External Review Runner Hardening** (`skills/dev-implementation/resources/scripts/run_external_review.py`): Tolerates severity tags without square brackets in reviewer output, strips backtick wrappers from integration results and roots in HLD files, adds `--dangerously-skip-permissions` to Antigravity CLI invocations, and supports optional `--developer-note` in Principal Review prompts.
- **BDD Traceability & Task Execution Tooling** (`skills/dev-implementation/resources/scripts/check_bdd_traceability.py`, `skills/dev-implementation/resources/scripts/compute_execution_order.py`, `skills/dev-implementation/resources/scripts/result_reports.py`): Normalizes whitespace and comma separation in Covers declarations, supports both `&` and `and` in dependency headers while including completed tasks from `features/done/`, and improves Dart test event JSON stream detection.
- **Brainstorming Server Idle Timeout** (`skills/dev-brainstorming/scripts/server.cjs`): Extends default idle timeout to 4 hours, configurable via `BRAINSTORM_IDLE_TIMEOUT_MS`.

---

## 1.16.0 — 2026-10-31

Delivers Two-Tier Project Memory (`scripts/resume_context.py`), Tri-Role Governance Model, multi-profile shell environment & shared history synchronization, new `resume-context` and `save-context` skills, Critical Rule 8 in `CRITICAL_RULES.md`, automatic context hooks across all 9 dev-lifecycle skills, and full JSON harvest export.

### Added

- **Two-Tier Context Engine** (`scripts/resume_context.py`, `docs/architecture/resume_context.py`): Delivers a zero-dependency Python CLI engine providing Tier 1 permanent project memory (`.devtool/PROJECT_LEDGER.md`) and Tier 2 active feature isolation (`.devtool/state/<epic_slug>.md` $\le 20$ lines and `.devtool/logs/activity_<epic_slug>.log`) protected by exclusive `fcntl.flock` concurrency locking (`.devtool/.memory.lock`). Automatically resolves primary repo root from git worktrees (`git rev-parse --git-common-dir`) and generates unified rollups into `.devtool/assistant_state.md` and `.devtool/activity_stream.log`.
- **JSON Harvest Serialization** (`scripts/resume_context.py`): Adds `--json` capability to export comprehensive context telemetry in machine-readable JSON format, including ledger milestones, active state snapshots, recent programmer activity logs, git working tree status, open contract RFCs, and active Kanban tasks.
- **Tri-Role Persona Governance Discipline**: Formalizes and enforces strict persona boundaries: Human Architect (Role 2.1 — Strategic decisions & approval gates), AI Assistant (Role 2.2 — Technical Advisor & Reviewer, strictly prohibited from editing production code), and AI Programmer (Role 2.3 — Senior TDD Software Engineer, executing Kanban tasks under strict TDD and bounded context boundaries). Deterministic handoff prompt emission via `--emit-prompt` covers 5 standard lifecycle scenarios (`principal-review`, `implement`, `cross-review`, `finish`, `assistant`).
- **Standalone `resume-context` & `save-context` Skills** (`skills/resume-context/`, `skills/save-context/`): New core skills to restore context on startup, check environment health, persist real-time decisions and activity logs to disk, and save non-destructive checkpoints without premature feature archiving.
- **Mandatory Memory & Persona Rule in Critical Rules** (`rules/CRITICAL_RULES.md`): Adds Section 8 establishing non-negotiable two-tier project memory hygiene, strict 20-line state ceiling, advisory file locking, and Tri-Role persona discipline across all agent runtimes.
- **Multi-Profile Shell Environment & History Sync** (`scripts/resume_context.py --sync-zshrc`): Synchronizes `.zshrc` across Antigravity and user home directories (`~/.zshrc` and `antigravity_homes/*`), establishes real-time shared history (`HISTFILE="$REAL_HOME/.zsh_history"`, `SHARE_HISTORY`), creates symlinks (`Projects -> AllProjects`), and defines universal shell aliases (`alias resume` and `alias save-context`).
- **Release Verification Harness Section 15** (`scripts/verify.sh`): Adds automated Section 15 verifying context memory management CLI capabilities, multi-epic concurrency locking, worktree routing, legacy migrations, and Tri-Role governance rules.

### Changed

- **Dev-Lifecycle Skills Context Integration**: Integrates automatic `resume_context.py` state/activity recording and handoff prompt hooks across 9 dev-lifecycle skills and templates (`dev-brainstorming`, `dev-designer`, `dev-lifecycle`, `dev-implementation`, `principal-review`, `cross-model-review`, `finishing-a-development-branch`, `handoff-template.md`, and `principal-review.md`).
- **Dev-Implementation Pre-Finish Hook**: Extends Stage 4 Pre-Finish Hook to execute `python3 scripts/resume_context.py --complete <slug> "<milestone>"` to record permanent milestones and archive feature states upon branch landing.

---

## 1.15.0 — 2026-10-25

Adds support for the Antigravity CLI (`agy`) with `Gemini 4 Argon (Medium)` as an external review engine for both Principal Review (Shift-Left design verification) and Cross-Model Review (Shift-Right code verification).

### Added

- **Antigravity CLI (`agy`) Review Engine** (`skills/dev-implementation/resources/scripts/run_external_review.py`): Integrates `agy` into the review runner with sandboxed execution (`--sandbox --mode plan`), automatic stdin streaming, and default model configuration to `"Gemini 4 Argon (Medium)"`. Supports custom model overrides via `--model`.
- **Review CLI Selection Coverage**: Expands CLI choices across `--kind principal` and `--kind code` to include `agy` alongside `claude`, `codex`, and `ollama`.
- **Automated Test Suite for `agy` CLI** (`skills/dev-implementation/resources/scripts/test_run_external_review.py`): Adds unit tests verifying `agy` execution flags, sandboxing, model defaults, and output parsing in both code review and principal review modes.

### Changed

- **Principal Review Procedure & Choice Prompt** (`skills/dev-lifecycle/references/principal-review.md`, `skills/principal-review/SKILL.md`): Updates the packaging checkpoint prompt and documentation to offer Antigravity CLI (`agy --model "Gemini 4 Argon (Medium)"`) alongside Claude CLI and Codex CLI.
- **Review Choice at Gate 4** (`skills/dev-implementation/SKILL.md`, `skills/dev-lifecycle/SKILL.md`, `skills/cross-model-review/SKILL.md`): Extends Gate 4 Review Choice Option 2 prompt (`command -v claude codex agy`) to include Antigravity CLI.
- **Critical Rules & Lifecycle Documentation** (`rules/CRITICAL_RULES.md`, `docs/lifecycles.en.md`, `docs/lifecycles.vi.md`): Authorizes `agy` under Critical Rules 5 & 6 as an allowed review CLI, and updates bilingual architecture documentation and triage guides.

---

## 1.14.0 — 2026-10-23

Decouples external AI review into two standalone skills (`principal-review` and `cross-model-review`), adds ad-hoc document and branch diff review modes with live streaming triage, establishes Critical Rules banning autonomous review triggers and infinite loops, and refactors orchestrators to delegate to the new standalone review skills.

### Added

- **Standalone Principal Review Skill** (`skills/principal-review/`): Extracts design document verification into a reusable, modular skill (`d3nexus:principal-review`) equipped with prompt templates, severity classification rules (Critical, Important, Minor), and revision loop protocols.
- **Standalone Cross-Model Review Skill** (`skills/cross-model-review/`): Extracts multi-model and local code review into an independent skill (`d3nexus:cross-model-review`) covering Claude CLI, Codex CLI, and local Ollama review passes, with dedicated triage protocols and setup guides.
- **Ad-Hoc Review Modes** (`skills/dev-implementation/resources/scripts/run_external_review.py`): Adds `--document <path>` for standalone document reviews outside epics and `--diff-range <base..head>` for ad-hoc git diff reviews between branches or commits.
- **Streaming Review & Live Triage Output** (`skills/dev-implementation/resources/scripts/run_external_review.py`): Streams raw model response tokens and dynamically extracts and renders live markdown triage tables as reviewer findings emerge.
- **Critical Rules Against Autonomous Reviews & Infinite Loops** (`rules/CRITICAL_RULES.md`): Mandates strict human checkpointing by forbidding AI agents from autonomously triggering Principal or Cross-Model reviews, and strictly prohibiting infinite re-review chaining by requiring human self-review and explicit developer confirmation after fixing findings.

### Changed

- **Orchestrator Delegation Refactor** (`skills/dev-lifecycle/SKILL.md`, `skills/dev-implementation/SKILL.md`): Refactors Stage 2 Gate 2 and Stage 3 Gate 4 review phases to invoke `d3nexus:principal-review` and `d3nexus:cross-model-review` directly while preserving hard gate invariants and loop properties.
- **Bilingual Lifecycle & Architecture Documentation** (`docs/lifecycles.en.md`, `docs/lifecycles.vi.md`): Updates Mermaid flowcharts, subgraphs, and bilingual text to document the standalone review skills at Stage 2 and Stage 3.
- **Task Archival & Lifecycle Sync**: Finalizes the `split_review_skills` epic with 100% test coverage and 19/19 BDD scenario traceability, archiving completed tasks into the epic record.

---

## 1.13.0 — 2026-10-21

Introduces full offline Local Model Review powered by Ollama, dependency-aware diff slicing with token budget enforcement, shared platform review checklists, multi-pass aggregation and triage tooling, 3-option Review Choice at Gate 4, and resilient test result parsing.

### Added

- **Local Model Review via Ollama** (`skills/dev-implementation/resources/scripts/local_review.py`, `skills/dev-implementation/resources/scripts/run_external_review.py`): Delivers a 100% free, offline, private code review engine connecting directly to local Ollama models (`qwen2.5-coder:14b`, `deepseek-r1:14b`, `llama3.3:70b`, etc.) over streamed NDJSON HTTP transport with automatic endpoint health checks and timeout controls.
- **Dependency-Aware Diff Slicing & Token Budgets** (`skills/dev-implementation/resources/scripts/local_review.py`): Intelligently chunks complex code diffs into bounded slices topologically ordered by dependency depth and constrained by configurable token budgets (`--token-budget`, `--pass-budget`), with graceful snippet markers (`[SNIP: remainder of file diff exceeds slice budget]`) to prevent context window blowouts.
- **Shared Platform Review Checklists & Verification Rules** (`skills/dev-implementation/references/review-rules.md`, `skills/dev-implementation/references/local-review-*.md`): Centralizes universal verification standards across mobile (Flutter, Android, iOS), web, Python, and Rust stacks, shared seamlessly between external reviewers (Claude/Codex CLI) and local reviewers (Ollama).
- **Multi-Pass Finding Aggregation & Deduplication** (`skills/dev-implementation/resources/scripts/local_review.py`): Executes concurrent or sequential review passes with live progress streaming, deduplicating matching findings across passes and producing structured markdown rounds in `review_results.md`.
- **Review Triage & Round Comparison Subcommands** (`skills/dev-implementation/resources/scripts/run_external_review.py`): Adds `run_external_review.py triage` to classify findings (accept/reject/fix) and `run_external_review.py compare` to track resolution and regression deltas across successive review rounds.

### Changed

- **3-Option Review Choice at Gate 4** (`rules/CRITICAL_RULES.md`, `skills/dev-lifecycle/SKILL.md`, `skills/dev-implementation/SKILL.md`): Extends the post-Gate 4 review decision to offer three explicit paths: Option 1 (Finish to Gate 5), Option 2 (Local model review via Ollama), and Option 3 (Cross-model review via Claude CLI or Codex CLI). Any findings generating Fix commits mandate a full Gate 4 rerun before offering Review Choice again.
- **Bilingual Lifecycle & Architecture Documentation** (`docs/lifecycles.*`, `docs/choosing-a-lifecycle.*`): Updates English and Vietnamese documentation, flowchart diagrams, and lifecycle guides to reflect the 3-option Review Choice workflow and local review capabilities.
- **Resilient Test Result Parsing & Archive Slug Matching** (`skills/dev-implementation/resources/scripts/result_reports.py`, `skills/dev-implementation/resources/scripts/sync_task_status.py`): Protects Dart test event parsing from malformed JSON lines or non-dict payloads, and supports interchangeable hyphens and underscores in epic directory slugs during task archival.

---

## 1.12.0 — 2026-10-19

Introduces mechanical task tamper protection, deterministic fast-model contract checks, bounded context injection, dynamic cross-model review recommendation at Gate 4, runtime skill slimming with diagram relocation to bilingual docs, and strict Python TIER-B verification.

### Added

- **Mechanical Task Tamper Guard** (`skills/dev-implementation/resources/scripts/run_task_checks.py`): Halts task execution and evidence collection (`TASK_TAMPERED_ERROR`) if active task files or their epic mirrors deviate in core sections (`Files`, `Verification`, `Definition of Done`, or `Covers`) from each other or committed `HEAD`.
- **Deterministic Fast-Model Contract Checks** (`skills/dev-implementation/resources/scripts/check_task_contract.py`): Rejects pytest `-k` expressions without exact node IDs (`path/to/test.py::test_name`), bans weak assertion patterns in BDD scenarios (`should be truthy`, `returns non-empty`), and requires non-empty grounded decisions for executable tasks.
- **Dynamic Cross-Model Review Recommendation** (`skills/dev-lifecycle/SKILL.md`): Dynamically prompts for Claude CLI or Codex CLI review at Gate 4 when fast executor models performed task execution.
- **Bounded Context Injection Protocol** (`skills/dev-designer/SKILL.md`, `skills/dev-lifecycle/references/handoff-template.md`): Establishes strict receiving-LLM execution guardrails (Bounded context, Strict spec fidelity, Zero test fakery, No contract repair) and mandatorily enforces grounded decision anchors and TOC generation.
- **Semantic Test Integrity Governance** (`skills/dev-implementation/SKILL.md`, `skills/dev-implementation/resources/scripts/audit_epic.py`): Gate 4 audit rejects reconstructed production logic in test fixtures, synthetic fixture substitutions, and wrapper exit code rewriting.

### Changed

- **Runtime Skill Slimming & Diagram Relocation** (`skills/dev-lifecycle/SKILL.md`, `skills/dev-implementation/SKILL.md`, `docs/lifecycles.*`): Slims `dev-lifecycle` below 2,500 words and `dev-implementation` below 4,500 words, removing all Mermaid fences from runtime skills while embedding synchronized bilingual state and resume diagrams in human-facing documentation.
- **Python TIER-B Requirement Enforcement** (`skills/dev-implementation/resources/scripts/check_task_contract.py`): Requires Python tasks to accompany linting with type checking (`mypy`, `pyright`, `ty`) or registered quality provider suites.
- **Pytest RED Recording Semantics** (`skills/dev-implementation/resources/scripts/run_task_checks.py`): Validates failure summaries to prevent exit 1 test selection or syntax failures from falsely recording as valid RED proof.

---

## 1.11.0 — 2026-10-18

Universalizes CRITICAL RULES across all AI Agent plugins and runtimes, restructures the Review Choice workflow into a strict post-Gate 4 verification loop, and enhances external review execution with live ANSI status streaming.

### Added

- **Universal Multi-Plugin Governance** (`rules/CRITICAL_RULES.md`): Extends mandatory critical rules to all AI Agent plugins, orchestrators, and subagents (Claude Code, Antigravity IDE, Cursor, Codex, Windsurf, OpenCode, and custom plugins) across projects and repositories.
- **Mandatory Review Choice Rule**: Strictly forbids bypassing Review Choice or auto-selecting Finish. Mandates developer choice between Finish and Cross-model review before proceeding to branch completion.
- **Live Status Streaming for Preconditions** (`skills/dev-implementation/resources/scripts/run_external_review.py`): Displays real-time ANSI status indicators and blocking step diagnostics while gathering audit and traceability facts.

### Changed

- **Looped Review Choice Workflow** (`skills/dev-lifecycle/SKILL.md`, `skills/dev-implementation/SKILL.md`): Moves Review Choice to evaluate after Gate 4 PASS (`Gate 4 PASS → Review Choice; Finish → Gate 5; Cross-model review → Gate 4 in full`). Every review round, decision, or Fix commit invalidates candidate SHA and requires a full Gate 4 rerun.
- **Lifecycle Documentation & Diagrams Synchronized** (`docs/lifecycles.*`, `docs/choosing-a-lifecycle.*`, `templates/AGENTS.md`): Updates English and Vietnamese documentation, flowchart diagrams, and templates to reflect the 5 approval gates, Handoff Choice, and post-Gate 4 Review Choice loop.

---

## 1.10.0 — 2026-10-18

Hardens the cross-model review workflow against parsing failures and malformed table rows, adds a fail-fast precondition architecture to protect API credit budgets, introduces smart hybrid diff inlining with multi-stack exclusions, and adds test quality rules prohibiting vacuous false-PASS loops.

### Added

- **Smart Hybrid Diff Inlining** (`skills/dev-implementation/resources/scripts/run_external_review.py`, `skills/dev-implementation/references/external-review-prompt.md`): Automatically inlines the filtered code diff directly into the prompt when within budget (<=1,500 lines and <=60 KB), transforming common reviews into single-turn executions while preventing prompt blowout on large changes. Full file change statistics (`git diff --stat`) are always included for complete visibility.
- **Multi-Stack Noise Excludes**: Comprehensive exclusion filters automatically omit noisy lock files, Flutter/Dart codegen (`*.g.dart`, `*.freezed.dart`), Android Gradle wrappers, Xcode metadata and assets (`*.pbxproj`, `*.xcassets`, `*.storyboard`, `*.xib`, `*.xcstrings`), Rust/Python generated protobufs/snapshots, and minified web assets from the inlined diff.
- **Fail-Fast Precondition Gates**: `collect_facts` now immediately halts execution (exit code 2 with `PreconditionFailedError`) without invoking the AI CLI if `audit_epic.py` fails, if any integration test command exits non-zero or times out, or if `check_bdd_traceability.py` fails, preventing wasted AI credits on broken builds.
- **Facts Timeout Isolation**: Added `--facts-timeout` parameter (default: 300s) separated completely from the AI reviewer CLI execution `--timeout` (default: 1800s).
- **Test Quality & Assertion Health Rule (`HLT-TEST-01`)** (`skills/code-health-audit/SKILL.md`, `skills/dev-implementation/SKILL.md`): Prohibits candidate iteration loops on build artifacts (e.g. WASM binaries, shared libraries, generated schemas) that assert conditions only inside `if path.exists()` without validating evaluated counts (`assert!(found > 0)`).

### Changed

- **Resilient Verdict & Finding Parser**: `run_external_review.py` now tolerates Markdown bold markers (`**Verdict:** PASS`), headings (`### Verdict: CHANGES REQUIRED`), and case variations. Severity tags (`Critical`, `Important`) are normalized to Title Case for case-sensitive blocking checks. `UNPARSED_BLOCKING` strictly requires bracketed tags to avoid false positives on conversational list items.
- **Table Cell Sanitization**: Strips Windows carriage returns (`\r`), converts internal newlines (`\n`) to spaces, and escapes pipe characters (`\|`) so each finding stays on exactly one table row, eliminating `unreadable findings row` failures.
- **Prompt Hierarchy & Negative Constraints**: Instructs reviewers on task-level scope vs. Gate 4 workspace quality orchestrator, compiled language TDD RED semantics, and strictly forbids bracketed severity tags in prose above the final verdict block.

### Fixed

- **Template Dollar Sign Collisions**: Switched prompt generation to `Template.safe_substitute()` so diffs containing raw shell variables (`$VAR`) or regex patterns do not crash the runner.

---

## 1.9.1 — 2026-10-16

Lets epic status synchronization handle overview documents that write the colon inside the bold label.

### Fixed

- **Epic Status lines with the colon inside the bold** (`skills/dev-implementation/resources/scripts/sync_task_status.py`): `sync_task_status.py epic <epic_dir> <status>` now rewrites `- **Status:** …` and `- **Trạng thái:** …` as well as `- **Status**: …`, so overviews written in that style no longer keep a stale Status after packaging, resuming or archiving.

---

## 1.9.0 — 2026-10-16

Makes epic tasks verifiable when they are handed to another model: a task reaches `done` only through evidence a script recorded by running the task's declared commands, traceability is proved by test results rather than identifier strings, every grader change is disclosed at Gate 4, and the developer can have the finished epic reviewed by the Claude CLI or the Codex CLI before Gate 4.

### Upgrade notes

- **Epics in flight must be retrofitted.** For a code epic (an overview with an `Integration test roots:` line), `sync_task_status.py task <id> done` now refuses a task file without a `## Verification` section with "retrofit required". Retrofit the remaining tasks through dev-designer's Updating an Existing Epic before continuing. Document epics are unaffected.
- **Run the done gate in the epic worktree.** It reads the evidence of the checkout it runs in and refuses from a checkout that lacks the task.
- **Results reports must be git-ignored** (for example `build/`), and results paths are read per file: only reports written by the current run count.

### Added

- **Task contract** (`skills/dev-designer/`): task files gain `## Files` (`Allowed files:` with `(new)` markers, `Read-only context:`), a `## Verification` table (`ID | Phase | Command | Expect | Needs`, phases `RED`/`GREEN`/`TIER-B`/`TIER-C`, `RED: n/a — <reason>`), Definition of Done bullets that reference rows or `(Gate 5)`, `## Stop and Report If` and `## Decisions Already Made`. HLDs gain `Protected paths:`, `Integration results:` and a `## Verification Environment` section. New `references/verification-rows.md` gives example rows and report commands per platform.
- **Design-time contract check** (`check_task_contract.py [--design]`): structure, grounding of paths and commands against the repository, and HLD declarations, run at dev-designer Step 3, the packaging preflight and Gate 3.
- **Evidence recorder** (`run_task_checks.py red|verify|status`): runs a task's Verification rows, checks scope against Allowed files and protected paths, and writes `.devtool/epic/<epic_dir>/evidence/<task_id>.json` with a tree fingerprint and patch-id; `status` previews the done gate.
- **Done gate** (`sync_task_status.py task <id> done`): refuses a code-epic task unless its recorded evidence matches the current table and tree, RED preceded the change, every covered identifier has a passing test case, and SCOPE passed.
- **Result-based traceability** (`check_bdd_traceability.py tests --results`, `result_reports.py`): reads JUnit XML and the Dart JSON reporter; an identifier passes only with a passed, non-skipped test case named after it.
- **Gate 4 audit** (`audit_epic.py`): checks every done task's committed evidence against its table and discloses protected-path changes, grader amendments, commits outside tasks and `(Gate 5)` items.
- **Cross-model review** (`run_external_review.py run|check`, `references/external-review-prompt.md`): after the last task, dev-implementation offers a Review Choice; the developer picks the Claude CLI or the Codex CLI, the reviewer runs read-only, rounds are recorded in `review_results.md`, and Critical or Important findings block Phase 4 until each has a decision.
- **Standard-library JUnit runner** (`scripts/run_unittest_junit.py`) for the kit's own `unittest` suites, and the epic's end-to-end and skill-text tests wired into `scripts/verify.sh`.

### Changed

- **One owner per identifier**: `check_bdd_traceability.py plan` fails an identifier named on more than one task's `Covers:` line.
- **dev-implementation**: Phase 2 records `red` and `verify` and passes the done gate before the single task commit; fixes made after the last task land as `[<EPIC>] Fix …` commits disclosed by the audit; Phase 4 runs the review check, `audit_epic.py`, the Integration results commands, `tests --results`, then `quality_check`.
- **dev-lifecycle and the handoff template**: Gate 4 criteria name the audit and result-based traceability; the packaging preflight runs the contract check; receiving agents never edit a task's grader sections.
- **subagent-driven-development**: for a task with a Verification table, the evidence file is the test evidence, implementers leave the change uncommitted, reviewers run `run_task_checks.py status`, and `review-package` gains a `WORKTREE` mode for uncommitted diffs.

### Fixed

- **Done tasks reach `done/`** (`sync_task_status.py`): `task <id> done` moves each checkout's `.devtool/features/<task_id>.md` into `.devtool/features/done/`, and back when the status leaves done, so the finishing hook's `archive-done` finds them.

---

## 1.8.1 — 2026-10-16

Tightens BDD integration traceability and epic lifecycle reliability: prevents ignored files from masking missing test coverage, accepts prose in task `Covers:` lines, reports non-UTF-8 files as usage errors, discovers remote-only epic branches before fetching, and fixes handoff staleness checks and queued packaging.

### Added

- **Lifecycle Signal Integration Tests** (`scripts/test_lifecycle_signals.py`): Standalone integration test suite testing lifecycle git signals against throwaway repositories: verifies remote branch discovery (`git ls-remote --heads`), fallback on unreachable remotes, handoff staleness check scoping against base branch, and queued epic packaging status synchronization and grep validation. Integrated into `scripts/verify.sh`.
- **Gitignore-Aware Test File Discovery** (`skills/dev-implementation/resources/scripts/check_bdd_traceability.py`): Scans integration test roots using `git -C <root> ls-files --cached --others --exclude-standard -z` so generated test reports, vendored code, and gitignored artifacts never count toward BDD scenario coverage. Falls back to directory walking when run outside a git repository.
- **Python E2E Integration Roots Default** (`skills/dev-designer/`): Adds `tests/e2e/` alongside `tests/integration/` in default integration test roots for Python projects.

### Changed

- **Fault-Tolerant Covers Parsing** (`skills/dev-implementation/resources/scripts/check_bdd_traceability.py`): Matches BDD scenario identifiers by token shape (`ID_TOKEN`) across `Covers:` lines, cleanly accepting trailing punctuation and descriptive prose (e.g., `Covers: SCN-01 (happy path), SCN-02.`) without causing false "unknown identifier" failures.
- **Strict UTF-8 Enforcement** (`skills/dev-implementation/resources/scripts/check_bdd_traceability.py`): Requires scenario documents (`.en.md`, `.vi.md`) and task files to be valid UTF-8, exiting immediately with usage code 2 and a clear error message instead of unhandled decode exceptions.
- **Direct Remote Branch Discovery** (`skills/dev-implementation/`): Entry-Point Detection checks remote branches using `for remote in $(git remote); do git ls-remote --heads "$remote" "epic/<epic_slug>"; done`, detecting epic branches pushed from other clones before any local `git fetch` runs, and falling back gracefully on unreachable remotes.
- **Handoff Staleness Scoping** (`skills/dev-lifecycle/references/handoff-template.md`): Scopes the handoff staleness check against `<base_branch>` instead of `HEAD`, preventing task commits on the epic branch from triggering false "stale handoff" warnings. Handles uncommitted designs when `auto_commit` is false.
- **Queued Epic Packaging & Review Re-Entry** (`skills/dev-lifecycle/`, `skills/dev-implementation/`): Preserves queued status when packaging epics (`Packaged (queued behind <epic>)`), allows interrupted tasks at `review` to re-enter at review verification instead of restarting implementation, and permits BDD retrofit commits to carry interrupted task status fields.

---

## 1.8.0 — 2026-10-15

Introduces automated 100% BDD-to-Test integration traceability tooling with Gate 4 verification, formalizes Stage 4 (Gate 5) Epic Handoff Choice and packaging lifecycle, and integrates entry-point detection and in-flight epic resume capabilities into `dev-implementation`.

### Added

- **BDD Integration Traceability Tooling** (`skills/dev-implementation/resources/scripts/check_bdd_traceability.py`): Standalone CLI tool with `plan` and `tests` modes enforcing 100% traceability between Gherkin BDD scenario identifiers (e.g. `[SCN-FEATURE-001]`) and executable test cases. Validates bracketed IDs, checks for stale references, and verifies test suites directly.
- **Scenario IDs and Covers Mapping in Design** (`skills/dev-designer/`): Requires all BDD scenarios to carry uppercase hyphenated scenario IDs, mandates a `Covers:` metadata line in Kanban task files, and requires Tier C BDD Automation coverage across all testable requirements.
- **BDD Traceability Enforcement in Implementation** (`skills/dev-implementation/`): Enforces that the System Integration Engineer (Tier C persona) authors an automated test for every identifier in the task's `Covers:` line. Gates task completion on `check_bdd_traceability.py tests --ids` exit 0, and runs full traceability verification before `quality_check` in Phase 4.
- **Gate 4 BDD Traceability Verification** (`skills/dev-lifecycle/`): Mandates that `check_bdd_traceability.py tests` exits 0 alongside `quality_check` PASS on the exact same commit SHA before passing Gate 4.
- **Epic Handoff Choice & Packaging Lifecycle** (`skills/dev-lifecycle/`): Introduces formal Stage 4 (Gate 5) handoff protocol with 4 explicit delivery options:
  1. *Pull Request & Review*: Push branch, open PR, and delegate to `pr_review`.
  2. *Push Branch*: Push epic branch to remote and notify user.
  3. *Local Merge*: Fast-forward / rebase merge directly to local base branch with post-merge verification.
  4. *Pack & Park*: Clean worktree, preserve branch, and archive tasks into `.devtool/epic/<epic_dir>/` for future handoff.
- **Entry-Point Detection & Epic Resume** (`skills/dev-implementation/`): Auto-detects whether an epic is starting fresh (Row 1) or resuming from an existing branch or worktree (Rows 4/6). Recreates worktrees when needed, discovers entry points, and provides BDD mapping retrofits for epics created before scenario identifiers.

---

## 1.7.1 — 2026-10-12

Enforces 100% BDD-to-Test Traceability rule across lifecycle design, implementation, and observation skills. Extends `dev-designer`, `dev-implementation`, and `writing-plans` with automated Tier C integration test suites and live web browser verification, introduces dedicated Web Frontend Tri-Persona and Python Clean Architecture support across project detection, worktree bootstrap, and 3-Tier Testing discipline.

### Added

- **100% BDD-to-Test Traceability Rule**: Enforced across `dev-designer`, `dev-implementation`, `writing-plans`, and `task-observer`. Mandates that 100% of BDD scenarios (`[Tier A - Unit]` and `[Tier C - Integration]`) in `bdd_scenarios.*.md` and task files map 1-to-1 to executable test cases; tasks and epics cannot be marked complete without full test suite coverage.
- **Web Frontend Tri-Persona Architecture** (`skills/dev-implementation/`): Introduces specialized Web Tri-Persona execution blocks (`##### 🌐 If Project Type is web:`) specifying `node --test` / Vitest for Tier A unit testing, `tests/e2e` host integration suites for Tier C, and live web browser verification via `browser_subagent` recording video (`.webp`) and screenshot artifacts.
- **Python Project Detection & Worktree Bootstrap** (`skills/dev-implementation/resources/scripts/`): Extends `detect_project_type.sh` to recognize Python environments (`pyproject.toml`, `setup.py`, `Pipfile`, `requirements.txt`), and `bootstrap_worktree.sh` to synchronize dependencies using `uv sync` (with fallback to `poetry install` or `pip install -r requirements.txt`).
- **Python 3-Tier Testing Standard & Tri-Persona** (`skills/dev-designer/`, `skills/dev-implementation/`): Integrates Python into the canonical 3-tier testing standard:
  - **Tier A (Unit Tests)**: `pytest tests/unit/` using `pytest-mock` and `unittest.mock`.
  - **Tier B (Tooling & Governance)**: Ruff formatting and linting (`ruff check .`, `ruff format --check .`), strict Mypy type-checking (`mypy --strict src`), and architectural boundary validation (`lint-imports`).
  - **Tier C (Acceptance & Integration)**: `pytest tests/integration/` and `pytest tests/e2e/`.
  - **Python Tri-Persona**: Red Team QA, Principal Backend Engineer (TDD Master), and System Integration & E2E Engineer.

---

## 1.7.0 — 2026-10-12

Introduces dedicated Python quality check provider (`d3nexus:python-quality-check`) with capability schema, manifest validator, and architectural governance via `import-linter`. Extends the automated onboarding engine (`setup_quality_check`) to detect Python projects (`pyproject.toml`, `uv.lock`, `requirements.txt`, etc.), and integrates Python into the multi-provider end-to-end acceptance test suite.

### Added

- **`python-quality-check`** (`skills/python-quality-check/`): dedicated provider for Python environments (`uv`, standard `python -m`, and `pytest`). Enforces Ruff formatting compliance (`uv run ruff format --check .`), Ruff static analysis (`uv run ruff check .`), strict Mypy type-checking (`uv run mypy --strict src`), Clean Architecture layer boundaries via Import-Linter (`uv run lint-imports`), Pytest unit test suites, and line coverage thresholds.
- **Python Quality Capability Schema & Validator** (`skills/python-quality-check/resources/schemas/python-quality.schema.json`, `validate_python_quality.py`): machine-readable JSON Schema and standalone CLI validator enforcing capability contracts and authoritative architecture checks for epic profiles.
- **Python Scaffolding Support** (`skills/setup_quality_check/resources/scripts/scaffold_quality_manifest.py`): auto-detects Python codebases via root markers (`pyproject.toml`, `uv.lock`, `requirements.txt`, `setup.py`, `Pipfile`), generates `.agents/quality/python-quality.json`, and registers `python-core` in `check_quality.json`.
- **Python Acceptance Verification** (`skills/quality_check/resources/scripts/test_quality_provider_acceptance.py`): end-to-end multi-provider acceptance test verifying Python provider registration, result reconciliation, and executive report emission.

---

## 1.6.0 — 2026-10-12

Introduces dedicated quality check providers for Flutter, Android Native, and iOS Native modeled on canonical digital wallet architecture templates, hardens quality contracts against false-PASS vulnerabilities and candidate SHA drift, and introduces an automated onboarding scaffolding engine.

### Added

- **`flutter-quality-check`** (`skills/flutter-quality-check/`): dedicated provider for Flutter and Melos multi-package workspaces modeled after `bloc_digital_wallet`. Enforces Dart formatting (`dartfmt.sh`), static analysis (`fvm flutter analyze`), Clean Architecture module boundaries (`check_module_boundaries.sh`), license headers (`check_license_header.sh`), package tests (`melos run test`), and LCOV coverage thresholds (`testWithCoverage.sh`).
- **`android-quality-check`** (`skills/android-quality-check/`): dedicated provider for Android Gradle multi-module codebases modeled after `android_digital_wallet`. Enforces Spotless formatting (`spotlessCheck`), Detekt static analysis (`detekt`), Binary Compatibility Validator (`apiCheck`), Konsist architectural governance (`:konsist-test:test`), unit testing (`testDebugUnitTest`), Jacoco coverage (`jacocoTestReport`), and Gradle daemon cleanup (`pkill -9 java`).
- **`ios-quality-check`** (`skills/ios-quality-check/`): dedicated provider for iOS Tuist and SwiftPM workspaces modeled after `ios_digital_wallet`. Enforces SwiftFormat (`swiftformat`), strict SwiftLint (`swiftlint`), ArchTests AST architectural governance (`swift test --package-path ArchTests`), framework boundary validation (`check_module_boundaries.sh`), unit testing (`swift test`), and profdata code coverage thresholds (`check_coverage_thresholds.sh`).
- **`setup_quality_check`** (`skills/setup_quality_check/`): automated scaffolding engine and operational skill that inspects repository roots, auto-detects project platforms (Flutter, Android, iOS, Rust, and Polyglot composites), and generates standardized `.agents/quality/check_quality.json` and platform capability manifests with zero configuration friction.
- **Multi-provider end-to-end acceptance test suite** (`skills/quality_check/resources/scripts/test_quality_provider_acceptance.py`): tests pure platform workspaces, composite repositories, and False-PASS vulnerability elimination.

### Changed

- **Quality contract validator (`validate_quality_contract.py`)**: hardened against False-PASS vulnerabilities F1–F3. Reject top-level PASS when checks fail (`contract_violation`), reject top-level PASS with sub-threshold coverage (`coverage_deficit`), reject stale candidate SHAs (`repository_sha_mismatch`), and reject empty command arrays (`command_array_empty`).
- **Result aggregator engine (`aggregate_quality_results.py`)**: synthesizes BLOCKED provider records for missing required providers and demotes contradictory provider results to BLOCKED.
- **Pre-release verification harness (`scripts/verify.sh`)**: step 13 now runs contract, schema, aggregation, Rust, Flutter, Android, iOS, scaffolding, and end-to-end acceptance test suites.

---

## 1.5.0 — 2026-10-09

Makes integrating a development branch safe: conflicts are resolved on the branch, inside its
worktree, and the base branch only ever receives a `--no-ff` merge of the exact tree that passed
verification — at finish time and after every epic task.

### Added

- **`integrate_branch.py`** (`finishing-a-development-branch/resources/scripts/`): a standard-library
  CLI with five commands — `sync-base` (fetch, fast-forward a local base that is behind, stop on
  divergence), `preflight` (read-only report of upstream commits and epics, overlap files, predicted
  tier, regenerate and manifest flags), `rebase` (backup ref, rerere, `--continue` / `--abort`),
  `verify-tier` (measures `noop` / `clean` / `conflicts` from zero-context net diffs) and `land`
  (`--no-ff` merge of the verified sha with pre- and postcondition checks and rollback). Exit codes
  0–4. Hardened against user git config (`rebase.updateRefs`, `rerere.autoUpdate`,
  `log.showSignature`, `core.quotePath`).
- **38 CLI tests** against temporary repositories, run by `scripts/verify.sh` step 12.
- **Conflict playbook** (`finishing-a-development-branch/references/conflict-playbook.md`): the
  `--ours` / `--theirs` reversal during a rebase, and the regenerate / Kanban-mirror / mechanical /
  semantic classification with a stop-and-ask template.

### Changed

- **`finishing-a-development-branch`**: Options 1 and 2 run *Update onto Base* — preflight, rebase
  in the worktree, re-bootstrap when manifests changed, verify by measured tier — and Option 1 lands
  through `integrate_branch.py land` instead of `git checkout <base> && git pull && git merge`. An
  already-pushed branch is never rebased.
- **`dev-implementation`**: new Phase 2 step 7 integrates the epic branch with `develop` after every
  task, with lighter task-boundary verification. Phase 1 runs `sync-base` before creating the
  worktree, and the Gate 3 checkpoint asks once for permission to fast-forward `develop`.
- **`dev-lifecycle`**: a Gate 4 🟢 belongs to the SHA it ran on; Stage 4 rebases, re-verifies by
  tier and lands with `--no-ff`.

### Fixed

- The pre-finish archival hook looked for `sync_task_status.py` only in the repository and the
  Antigravity install, so under Claude Code it skipped archival silently. It now resolves the script
  through `SKILL_DIR` and stops loudly when it is missing.
- Restoring the main checkout before archival re-dirtied it and aborted the first merge. Archival
  copies are now restored only when `land` names them as colliding, after archival.

---

## 1.4.3 — 2026-10-04

Standardizes modern Mermaid diagram syntax, Graphviz DOT conventions, and Markdown lint rules across the development and document lifecycles.

### Added

- **Modern Mermaid syntax standard**: Mandates `flowchart` over deprecated `graph` syntax, enabling per-subgraph `direction` controls, richer styling, and AST stability. Requires enclosing node labels with special characters (parentheses, brackets, colons) in double quotes.
- **Graphviz (DOT) conventions**: Enforces semantic node shapes (`box`, `diamond`, `cylinder`, `ellipse`), statement terminating semicolons, quoted labels, and `cluster_` subgraph naming.
- **Markdown linting standards**: Enforces single H1 (MD025), sequential heading increments (MD001/MD003), spaces after `#` (MD018), and mandatory language tags on fenced code blocks (MD040).
- **Automated mechanical validation**: Extended `check_document.py` with AST checks for legacy Mermaid `graph`, unquoted special-character labels, missing fence language tags, heading whitespace, and DOT statement syntax.
- **Regression test coverage**: Added unit tests in `test_check_document.py` validating detection of legacy Mermaid syntax, untagged code fences, and heading format issues.

### Changed

- **`dev-lifecycle` and `doc-lifecycle`**: Integrated Markdown and modern diagram standards directly into their Document Contracts, Gate criteria, and Red Flags.
- **`dev-designer`**: Updated Step 1 architecture prompt to default to `mermaid flowchart TD` (explicitly prohibiting legacy `graph TD`).
- **`dev-brainstorming`, `doc-brainstorming`, `writing-plans`, `doc-designer`, `doc-implementation`, `doc_quality_check`, `brainstorming`, and `decision-records`**: Added explicit diagram and markdown lint rules into drafting guidelines and self-review checklists.

---

## 1.4.2 — 2026-10-03

Makes bilingual, navigable design documentation a verified contract across the development and
document lifecycles.

### Added

- **Bilingual lifecycle artefacts**: specs, HLD/overview documents, BDD scenario documents,
  non-epic implementation plans, document outlines, and published documents now require a
  canonical English `.en.md` file and a synchronized Vietnamese `.vi.md` translation.
- **Complete table-of-contents contract** for every lifecycle document regardless of length.
  Implementation plans must also link every `### Task` heading.
- **Lifecycle document regression tests** covering missing translations, omitted variants,
  heading-structure drift, incomplete tables of contents, short documents, and decorated ToC
  headings.

### Changed

- **`dev-designer`** now generates bilingual HLD and BDD scenario pairs; `writing-plans` generates
  bilingual implementation-plan pairs. Kanban `task_*.md` files remain English-only.
- **`dev-brainstorming`, `doc-brainstorming`, `doc-designer`, and `doc-implementation`** now create,
  synchronize, and mechanically verify both language variants before their approval gates.
- **`dev-lifecycle` and `doc-lifecycle`** explicitly carry the bilingual and ToC requirements in
  their handoff contracts and red flags.
- **`doc_quality_check`** now requires both variants in the same run, checks heading-shape parity,
  verifies complete ToC coverage, and audits semantic translation parity.
- **`dev-implementation`** consumes `bdd_scenarios.en.md` as the canonical behavioral contract.

### Verification

- `scripts/verify.sh` now runs the lifecycle document contract suite as a release gate.

---

## 1.4.1 — 2026-10-02

Adds a mandatory critical rule prohibiting unauthorized remote git push operations and improves worktree bootstrapping resilience.

### Added

- **Git push operations guard** in `rules/CRITICAL_RULES.md`, strictly prohibiting agents from running `git push` to remote repositories without explicit user permission or confirmation.

### Fixed

- **Worktree bootstrap script** (`bootstrap_worktree.sh`) now falls back to locating `copy_secure_files.sh` directly within the installed plugin directory when not vendored in `.agents/`.
- **Kanban task status synchronizer** (`sync_task_status.py`) falls back to `sanitize_slug(epic_dir)` to prevent lookup failures during task synchronization.

---

## 1.4.0 — 2026-09-28

Adds Codex distribution while keeping one shared skill library for Codex, Claude Code, and
Antigravity.

### Added

- **Codex plugin manifest** at `.codex-plugin/plugin.json`, with discovery metadata, starter
  prompts, and the existing `skills/` directory as its skill source.
- **Codex installation and update instructions** in the README, including the distinction
  between GitHub marketplace distribution and submission to OpenAI's public Plugins Directory.
- **Codex tool mapping** in `using-superpowers`, covering skill loading, file and shell tools,
  optional subagents, and explicit rule loading through a project's `AGENTS.md`.

### Changed

- The shared `.agents/plugins/marketplace.json` uses a local source path at the repository root,
  so Codex resolves the plugin from the checked-out marketplace.
- Project scaffolding includes Codex installation commands and explicit instructions to read
  rules from the project or installed plugin. The bootstrap hook directs agents to the runtime
  tool mapping instead of assuming Claude's `Skill` tool exists.
- `release.sh` requires dated release notes and a newer version, releases from `main`, and keeps
  the root, Claude, and Codex manifests plus Claude marketplace versions synchronized. It
  verifies again after the bump and prints Codex refresh commands.
- `verify.sh` checks Codex metadata, shared skill paths, marketplace identity, version agreement,
  dated release notes, and README anchors in addition to the existing checks.

### Fixed

- Claude marketplace metadata still advertised `1.3.0` after the plugin reached `1.3.1`.
- The shared marketplace described `./` as a remote URL instead of a local plugin path.

### Upgrading

Install in Codex:

```bash
codex plugin marketplace add DanhDue/ai-agent-tools
codex plugin add d3nexus@danhdue-agent-tools
```

Start a new thread after installation. Existing consuming projects should merge the **Rules**
section from [templates/AGENTS.md](templates/AGENTS.md) so Codex reads the kit's rule files.
Claude Code and Antigravity users can use their existing update commands.

---

## 1.3.1 — 2026-09-18

Adds planning-mode interception guards to prevent agents from bypassing the d3nexus workflow
by writing `implementation_plan.md` directly (the Antigravity native planning artifact).

### Changed

- **`dev-lifecycle`**: Added `<HARD-GATE>` prohibiting `implementation_plan.md` creation.
  Added 2 new Red Flags (writing `implementation_plan.md`, skipping brainstorming).
  Added Rationalization Table covering 5 common bypass excuses.
- **`dev-brainstorming`**: Expanded `<HARD-GATE>` to explicitly cover `implementation_plan.md`
  as a gate bypass.

---

## 1.3.0 — 2026-09-17

Splits `brainstorming` into a development variant and a documentation variant, and makes the
document lifecycle's inception stage mandatory.

### Added

| Skill | What it does |
|---|---|
| `dev-brainstorming` | Turns an idea for code work into an approved design spec. The former `brainstorming`, with the document branch removed. Keeps the visual companion and its server scripts |
| `doc-brainstorming` | Turns an idea or a document request into an approved content spec. Written around what a document must say rather than around architecture. No visual companion |

- **`scripts/verify.sh` gains step 10.** It fails when either orchestrator names the `brainstorming`
  router instead of a concrete variant. The check is scoped to the two orchestrators and to the two
  forms that denote the skill, because `brainstorming` is also an ordinary English word and a
  repo-wide sweep like step 9's would fire on four legitimate uses.

### Changed

- **`brainstorming` is now a router.** It keeps its name and path, holds one question — idea,
  document, or coding — and invokes the matching variant. It has no default: an unclear answer is
  asked about again rather than guessed at. Everything that names `d3nexus:brainstorming` today
  keeps working, including the session-start hook and `rules/CRITICAL_RULES.md`.
- **`doc-lifecycle` Stage 0 is mandatory, and the gates renumber from three to four.** Gate 1 is now
  spec approval; the former gates 1, 2 and 3 become 2, 3 and 4. The stage was optional, and its skip
  condition asked whether the content was already known — a question an agent answers yes to
  essentially always. The stage is now required to *happen* while its depth still scales, so a
  runbook's spec is three sentences.
- **The upstream escape to `lean-product-lifecycle` splits asymmetrically.** `dev-brainstorming`
  keeps the original trigger. `doc-brainstorming` fires only when the document *is* a product
  argument whose idea has no evidence; a runbook or reference page never triggers it.
- **Each variant can correct a misroute to its sibling**, using the existing test: if the work
  changes a file that ships in the build, it is code.
- `dev-lifecycle` Stage 1 now names `dev-brainstorming`; its five gates and stage order are
  unchanged.
- Stage entry in both orchestrators is now imperative — a stage is entered by invoking its skill,
  not by reading its description and doing the work. `dev-lifecycle` had never contained the word
  "invoke", which is why agents skipped Gate 1.
- Guidance in `dev-brainstorming` that leaned toward code is no longer branch-conditional, since the
  branch is gone.

### Fixed

- Fifteen stale `doc-lifecycle` gate numbers across `doc-designer`, `doc-implementation` and
  `doc_quality_check`, left wrong by the renumber.
- A dead path in `dev-brainstorming` to `skills/brainstorming/visual-companion.md`, which the rename
  broke at exactly the point where the user had just accepted the visual companion.
- A claim in `dev-brainstorming` that `dev-lifecycle` has four approval gates. It has five.

### Upgrading

No action is required. `d3nexus:brainstorming` still resolves, and now asks which kind of work you
want before routing. Name `d3nexus:dev-brainstorming` or `d3nexus:doc-brainstorming` directly to
skip the question. Anything that quotes `doc-lifecycle` gate numbers needs re-reading: they shifted
by one.

---

## 1.2.0 — 2026-09-17

Adds the **Document Lifecycle Suite**: work whose deliverable is a document now has its own
lifecycle, its own quality gate and its own stage skills, instead of being forced through gates
built for code.

### Added

| Skill | What it does |
|---|---|
| `doc-lifecycle` | Orchestrates document work through three gates — brief and outline, verification, sign-off |
| `doc-designer` | Establishes the audience, classifies the document into exactly one Diátaxis type, produces the outline and the section breakdown |
| `doc-implementation` | Drafts section by section, one commit each, reusing the existing Kanban machinery unchanged |
| `doc_quality_check` | The documentation quality gate: refusal rule, mechanical checks, type conformance, content audit |
| `decision-records` | Architecture Decision Records in Michael Nygard's format, plus spike reports |

- **`brainstorming` gains two exits.** It now routes to `doc-designer` for document deliverables, and
  **upstream** to `lean-product-lifecycle` when the problem space was never validated — a route that
  did not previously exist in that direction.
- **`scripts/verify.sh` gains two checks.** Step 8 fails when a skill's own supporting file is
  referenced by nothing; it found seven pre-existing orphans on its first run, including a second
  reviewer prompt that had never been wired in. Step 9 fails when a live file still names a
  pre-rename skill.
- **`docs/lifecycles.en.md`** — reference: what each lifecycle is for, what it produces, and its
  process flow. **`docs/choosing-a-lifecycle.en.md`** — how-to: picking one for a specific piece of
  work, including when to skip all of them. Both carry a Vietnamese variant.
- **`docs/adr/`** — decision records for this repository, starting with why the documentation
  quality gate is a separate skill.
- **`evals/doc-designer/mixed-mode-material`** — the first ablation case for a documentation skill.
  Arm A 5/5, arm B 2/5. The report leads with where the baseline beat the skill.

### Changed

- **`rules/CRITICAL_RULES.md`** now selects the quality gate by the kind of work: `@quality_check`
  for anything that changes a file shipping in the build, `@doc_quality_check` for prose. The
  previous mandate was unsatisfiable for a Markdown deliverable.
- **`skills/quality_check/SKILL.md` is unmodified.** The documentation gate is a separate skill
  precisely so that the gate guarding every merge in every project did not have to change.

> [!CAUTION]
> **Breaking.** Three skills are renamed. `/d3nexus:epic-lifecycle`,
> `/d3nexus:epic-designer` and `/d3nexus:epic-implementation` no longer resolve, and any
> per-project `AGENTS.md` naming them must be updated.

### Renamed — the development lifecycle

"Epic" becomes the umbrella term covering both development and documentation work, so the
development lifecycle takes a name that distinguishes it:

| Old | New |
|---|---|
| `epic-lifecycle` | `dev-lifecycle` |
| `epic-designer` | `dev-designer` |
| `epic-implementation` | `dev-implementation` |

Each renamed skill keeps the word "epic" in its `description`, so a request phrased as epic-scale
work still activates it. `finishing-a-development-branch` and the directory `.devtool/epic/` are
unchanged — both kinds of epic live there, distinguished by a `Kind:` field. There is no data
migration, and the historical epic records under `.devtool/` deliberately keep the old names.

### Changed — source fidelity

- `check_source_fidelity.py` becomes a multi-source registry instead of a Lean-Product-only guard,
  and `verify.sh` step 7 is retitled accordingly.

---

## 1.1.1 — 2026-09-17

Strengthens the `quality_check` master governance skill by making Tier B zero-tolerance explicit and introducing Tier C2 Native Build Smoke Testing.

### Changed — quality_check

- **Tier B Zero-Tolerance Enforcement**: Formally documents that all analyzer errors, compiler warnings, module boundary leaks, formatting issues, and license headers must be 100% resolved (0 errors, 0 warnings).
- **Tier C2 Native Build Smoke Gate**: Adds an explicit binary compilation check (`flutter build apk --debug`, `./gradlew assembleDebug`, `xcodebuild build`) to Tier C before merging, closing the blind spot where headless tests pass but native binary assembly fails.
- **Reporting**: Updates the 3-Tier Automated Test Results table to track Tier C1 (Integration Flows) and Tier C2 (Native Build Smoke Gate) separately.

---

## 1.1.0 — 2026-09-16

Adds the **Lean Product Lifecycle Suite**: four skills covering upstream product discovery, for
deciding *what to build and for whom* before `epic-lifecycle` takes over the engineering. Also adds
a reusable harness for measuring whether a skill changes agent behaviour at all.

### Added — Lean Product Lifecycle Suite

Four skills implementing Dan Olsen's Lean Product Process, grounded in *The Lean Product Playbook*
(Wiley, 2015).

| Skill | Covers | Produces |
|---|---|---|
| `lean-product-lifecycle` | Orchestration, three human gates, five guardrails | routes the other three |
| `lean-market-discovery` | Steps 1–2: target customer, underserved needs | `01_problem_space_spec.md` |
| `lean-value-strategy` | Step 3: Kano classification, competitive grid | `02_value_proposition_spec.md` |
| `lean-mvp-scoping` | Step 4: chunking, ROI, MVP candidate grid | `03_mvp_feature_backlog.md` |

Artefacts land in `.devtool/product/<slug>/`. The Gate 3 backlog is consumed directly by
`epic-designer`.

Process steps 5 (build an MVP test) and 6 (test with customers) are **not implemented**. The
orchestrator says so at Gate 3 rather than implying the journey is complete.

### Added — skill ablation harness (`evals/`)

Measures whether a skill changes behaviour, rather than whether an agent holding it can recite it.
Each scenario runs with the skill, without it, and optionally with the pre-correction rules; a third
agent grades all arms blind against a rubric that cites the book rather than the skill.

Five reusable cases, a protocol, and pre-correction fixtures. Not wired into `verify.sh` — each run
costs real agent invocations, so it belongs at release time or after a skill is edited.

### Added — source-fidelity regression gate

`scripts/check_source_fidelity.py`, wired into `scripts/verify.sh` as step 7. Fails the build if any
of six corrected errors reappears in `skills/lean-*/` or `docs/books/`. Every rule was confirmed to
fire on an injected regression.

### Fixed — six errors in the documentation this suite was derived from

The suite was originally specified from three LLM-written summaries in `docs/books/`, not from the
book. Reading the primary source found six behaviour-changing errors that had propagated through
four layers of artefacts. All are corrected in `docs/books/` at source, with provenance headers
naming the book as the authority. Evidence with the author's wording:
`.devtool/epic/lean_product_suite/source_fidelity_review.md`.

| Was | Is |
|---|---|
| "MVP = ROI cells 1–3" | All must-haves enter v1 regardless of ROI rank |
| Guardrail 1 forbids solution-space talk | Capture, convert, park — Olsen's rule is *separate and alternate* |
| 6-layer PMF Pyramid | 5-layer Pyramid **and** a separate 6-step Process; UX is the top layer |
| Gate 1 bar `OS >= 10` | `> 15` attractive · `10–15` marginal · `< 10` unattractive |
| Importance and Satisfaction both 1–10 | 5-point unipolar / 7-point bipolar, normalized before use |
| 3×3 grid is the ROI method | Numeric ROI is primary; the grid is Olsen's declared fallback |

"Cupcake MVP" was also removed as an attribution error — Figure 7.1 is adapted from **Jussi
Pasanen**; the cupcake metaphor is Brandon Schauer's and does not appear in the book.

### Known limitations

Stated because they change how much to trust this suite, not as boilerplate.

- **No measured advantage over an unaided agent.** Two scenarios were ablated with a blind judge.
  Both scored **0 delta** — a competent agent without the skill reached the same decisions. The
  process layer (gates, artefacts, session resumption) is untested and is where the value plausibly
  sits, but that is a belief, not a measurement.
- **One correction has measured value, one does not.** Against an arm carrying the pre-correction
  rules: the `OS >= 10` and scale corrections scored **+3**; the `cells 1–3` correction scored
  **0**, because the agent overrode the broken rule unprompted.
- **`lean-value-strategy` and `lean-product-lifecycle` have never been ablated.** Three of five
  cases are unrun.
- **n = 1 per arm.** `evals/protocol.md` requires three runs before a result is cited as settled.
- Results and full reasoning: `evals/results/2026-09-16-baseline/report.md`.

### Notes

- Skill count 42 → 47.
- `evals/` must stay outside `check_source_fidelity.py`'s glob — its fixtures deliberately contain
  the corrected errors.
