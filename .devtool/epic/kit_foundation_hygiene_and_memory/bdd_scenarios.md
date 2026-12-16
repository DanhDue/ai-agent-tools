# Kit Foundation Hygiene, Charter Mobile Globs, and Context Memory Hardening BDD Scenarios

## Table of Contents

- [1. Happy Path Scenarios (HP)](#1-happy-path-scenarios-hp)
- [2. Edge Case and Boundary Scenarios (EC)](#2-edge-case-and-boundary-scenarios-ec)
- [3. State Transition Scenarios (ST)](#3-state-transition-scenarios-st)
- [4. Architecture and Isolation Scenarios (AR)](#4-architecture-and-isolation-scenarios-ar)
- [5. Fault Resilience and Error-Handling Scenarios (FR)](#5-fault-resilience-and-error-handling-scenarios-fr)

## 1. Happy Path Scenarios (HP)

```gherkin
Scenario: [KFHM-HP-01] [Tier C - Integration] Charter init detects standalone Android Native Gradle, Konsist, BCV, and project-rule globs
Given a temporary git repository containing tracked files "build.gradle.kts", "settings.gradle.kts", "gradle/libs.versions.toml", "buildSrc/src/main/kotlin/Build.kt", "app/build.gradle.kts", "app/proguard-rules.pro", "app/src/main/AndroidManifest.xml", "konsist-test/src/test/kotlin/ArchTest.kt", "packages/wallet/api/wallet.api", "features/pay/api/pay.api", "PROJECT_RULES.md", and ".agents/rules/mobile.md"
When "project_charter.py init --repo <repo>" executes
Then ".agents/config/charter.json" is written with "tier" equal to "client-production" and exit code 0
And "load_bearing_paths" contains "build.gradle*", "settings.gradle*", "gradle/libs.versions.toml", "buildSrc/**", "app/build.gradle*", "app/proguard-rules.pro", "app/src/main/AndroidManifest.xml", "konsist-test/**", "packages/*/api/**", and "features/*/api/**"
And "behaviour_doc_paths" contains "PROJECT_RULES.md" and ".agents/rules/**"

Scenario: [KFHM-HP-02] [Tier C - Integration] Charter init detects standalone iOS Native Tuist, SwiftPM, ArchTests, Info.plist, and entitlements globs
Given a temporary git repository containing tracked files "Project.swift", "Workspace.swift", "Tuist.swift", "Tuist/Package.swift", "Package.swift", "ArchTests/LayerTests.swift", "App/Resources/Info.plist", and "App/Signing/Wallet.entitlements"
When "project_charter.py init --repo <repo>" executes
Then ".agents/config/charter.json" is written with "tier" equal to "client-production" and exit code 0
And "load_bearing_paths" contains "Project.swift", "Workspace.swift", "Tuist.swift", "Tuist/**", "Package.swift", "ArchTests/**", "App/Resources/Info.plist", and "**/*.entitlements"

Scenario: [KFHM-HP-03] [Tier C - Integration] D3NEXUS_OBS_DIR overrides stale repo-local observation logs and allocate_next_id advances archive/.id-floor skipping date-prefixed files
Given a temporary git repository with a repo-local "skill-observations/observation-log/0010-local-stale.md" entry and a separate directory "<pinned>/observation-log/" containing "0042-pinned-shared.md", "2026-11-25-date-named.md", and "archive/.id-floor" set to "41"
When "observation_log_tools.py search shared" and "observation_log_tools.py next-id" run from inside the temporary repository with "D3NEXUS_OBS_DIR" set to "<pinned>"
Then "search" exits with code 0, prints "#0042 [open]", and omits "#0010"
And "next-id" exits with code 0, prints "0043" to stdout, and updates "<pinned>/observation-log/archive/.id-floor" to "43"

Scenario: [KFHM-HP-04] [Tier C - Integration] Compact context preserves Next Immediate Step and Repo/Task Status ahead of long decisions with an explicit truncation pointer
Given a repository whose ".devtool/state/demo_epic.md" follows canonical "# Active Epic: demo_epic" format containing 14 decision bullets under "## Recent Decisions Locked:", "- Implementing wave 2" under "## Repo/Task Status:", and "- Run task_04 verification" under "## Next Immediate Step:"
When "resume_context.py --compact --no-sync-title --epic demo_epic" runs against the repository
Then the command exits with code 0 and encoded UTF-8 stdout length is <= 4096 bytes
And stdout includes "- Run task_04 verification" and "- Implementing wave 2" ahead of truncated decision bullets, omits raw "## " section-heading lines from the snapshot bullets, and includes a "... (truncated " marker referencing ".devtool/state/demo_epic.md"

Scenario: [KFHM-HP-05] [Tier C - Integration] Completing a standalone plan or spec stamps multi-line wrapped Status list items to Done without leaving dangling continuation lines or deleting nested sub-bullets
Given a repository with a standalone spec "docs/superpowers/specs/2026-12-17-wrap-epic-design.md" containing a wrapped multi-line bullet "- **Status**: Draft (waiting on\n  upstream contract review before commit)\n  - sub note preserved" followed by "- **PIC**: trananh"
When "resume_context.py --complete-standalone wrap_epic 'Completed wrapped status test' --no-sync-title" runs
Then the command exits with code 0, rewrites the status bullet in "docs/superpowers/specs/2026-12-17-wrap-epic-design.md" to start with "- **Status**: Done (", removes the indented continuation line "upstream contract review before commit)", and preserves both "  - sub note preserved" and "- **PIC**: trananh" on the immediately following lines

Scenario: [KFHM-HP-06] [Tier C - Integration] Pytest session conftest strips ambient GIT_* variables without disabling direct sync_window_title unit tests
Given an isolated temporary repository without ".vscode/settings.json" and ambient environment variables "GIT_DIR" and "GIT_WORK_TREE" exported before launching pytest
When pytest executes a test inside that session checking "os.environ" and invoking "resume_context.sync_window_title(temp_repo, epic_slug='title_probe')"
Then none of the 8 ambient Git repository-pointer variables ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_PREFIX") exist in "os.environ" during test execution
And "D3NEXUS_NO_SYNC_TITLE" is not set by "tests/conftest.py", allowing "sync_window_title" to write "window.title" inside "<temp_repo>/.vscode/settings.json"

Scenario: [KFHM-HP-07] [Tier C - Integration] bin/d3nexus dispatches obs-next-id in alphabetical registry order, project-charter docs list native mobile detection, and scripts/verify.sh registers Section 52 suites
Given the kit repository containing "bin/d3nexus", "skills/dev-lifecycle/references/project-charter.md", and "scripts/verify.sh"
When "./bin/d3nexus obs-next-id --log-dir <temp_obs_log>" runs against a temporary observation-log directory containing "0007-sample.md"
Then "bin/d3nexus" exits with code 0 and prints "0008", "list(SUBCOMMANDS.keys())" in "bin/d3nexus" equals "sorted(SUBCOMMANDS.keys())" with "obs-next-id" registered, "project-charter.md" documents standalone Android Native and iOS Native glob detection, and Section "52" of "scripts/verify.sh" lists all five "tests/test_kfhm_*_integration.py" suites
```

## 2. Edge Case and Boundary Scenarios (EC)

```gherkin
Scenario: [KFHM-EC-01] [Tier C - Integration] Charter init emits zero unmatched native Android or iOS globs on Rust, Python, Flutter, and OSS kit repositories
Given four temporary git repositories shaped purely as Rust ("Cargo.toml"), Python ("pyproject.toml"), Flutter ("pubspec.yaml", "android/app/build.gradle", "ios/Runner/Info.plist"), and OSS plugin ("plugin.json", "rules/CRITICAL_RULES.md", "skills/a/SKILL.md")
When "project_charter.scaffold_charter(repo)" runs on each of the four repositories
Then none of the four generated charters contains unmatched standalone native globs ("konsist-test/**", "Project.swift", "Tuist.swift", "ArchTests/**", "**/*.entitlements", "PROJECT_RULES.md")
And every emitted glob in "load_bearing_paths" and "behaviour_doc_paths" matches at least one tracked file in its repository

Scenario: [KFHM-EC-02] [Tier C - Integration] Observation schema check rejects duplicate active IDs with exit 1 while ignoring historical duplicates in archive/
Given a temporary "observation-log/" containing two valid active files sharing ID 2150 ("2150-first-collision.md" and "2150-second-collision.md") alongside "archive/2122-old-a.md" and "archive/2122-old-b.md"
When "observation_log_tools.py check --log-dir <log_dir>" runs, and then runs again after removing "2150-second-collision.md"
Then the first run exits with code 1 and prints "duplicate observation id 2150: 2150-first-collision.md, 2150-second-collision.md"
And the second run exits with code 0 and prints "ok   checked 1 active observation files" without failing on "archive/2122-*.md"

Scenario: [KFHM-EC-03] [Tier C - Integration] Observation check ignores broken D3NEXUS_OBS_DIR in default repo mode with exit 0 while failing exit 2 on missing explicit --log-dir or D3NEXUS_OBS_LOG
Given a temporary git repository with no local "skill-observations/" directory and "D3NEXUS_OBS_DIR" pointing to "<tmp>/nonexistent_obs_workspace"
When "observation_log_tools.py check" runs in default repo mode versus with "--log-dir <tmp>/missing_explicit" or "D3NEXUS_OBS_LOG=<tmp>/missing_env_log"
Then default repo mode exits with code 0 and prints "ok   observation-log not present (skipped)"
And both explicit override invocations exit with code 2 and write "not found" naming "--log-dir" or "D3NEXUS_OBS_LOG" to stderr

Scenario: [KFHM-EC-04] [Tier C - Integration] Suppression-wins precedence ensures --no-sync-title and D3NEXUS_NO_SYNC_TITLE override --sync-title and all implicit title syncs regardless of flag order
Given a temporary git repository with a pre-existing ".vscode/settings.json" whose SHA-256 digest is D0 (and a second sibling repository without a ".vscode/" directory)
When "resume_context.py" runs with "--sync-title --no-sync-title", "--no-sync-title --sync-title --all-repos", "--sync-title" under "D3NEXUS_NO_SYNC_TITLE=1", and "--state --no-sync-title --epic e1 --status 'Active'"
Then every invocation exits with code 0, standalone "--sync-title" invocations print "Window title synchronization skipped (--no-sync-title or D3NEXUS_NO_SYNC_TITLE active)", the first repository's ".vscode/settings.json" digest remains equal to D0, and the second repository still has no ".vscode/" directory

Scenario: [KFHM-EC-05] [Tier C - Integration] Paused status detection matches word-bounded stop/stopped and quota, --keep-pending preserves pending decisions, and actual clearance emits a single-line notice
Given a repository with an active pending decision for epic "quota_epic" in ".devtool/state/pending_decision.json"
When "resume_context.py --state --no-sync-title --epic quota_epic" runs sequentially with "--status 'Stopped on quota_low'", "--status 'Working nonstop' --keep-pending", "--status 'Working nonstop'", and a second "--status 'Working nonstop'"
Then the first two calls preserve the pending decision in "pending_decision.json" and print exactly 1 stdout line "Recorded state for epic 'quota_epic'"
And the third call clears "pending_decision.json" and prints exactly 1 stdout line "Recorded state for epic 'quota_epic' (cleared pending decision; pass --keep-pending to retain)", while the fourth call (with no pending decision left) prints "Recorded state for epic 'quota_epic'"

Scenario: [KFHM-EC-06] [Tier C - Integration] Token-throttling compact acceptance check passes --no-sync-title and preserves .vscode/settings.json SHA-256 invariance
Given the repository's "tests/test_token_throttling_acceptance.py::test_tto_fr_04_quantitative_byte_caps_and_fail_loud" acceptance test exercising "scripts/resume_context.py --compact"
When pytest executes "tests/test_token_throttling_acceptance.py::test_tto_fr_04_quantitative_byte_caps_and_fail_loud" while ".vscode/settings.json" exists in the checkout
Then the test passes with exit code 0 and the SHA-256 digest of ".vscode/settings.json" after the test equals its SHA-256 digest before the test
```

## 3. State Transition Scenarios (ST)

```gherkin
Scenario: [KFHM-ST-01] [Tier C - Integration] Concurrent allocate_next_id and close_observations processes serialize via fcntl.flock without floor regression or duplicate IDs
Given a temporary "observation-log/" directory containing "0150-closable.md", "0100-seed.md", and "archive/.id-floor" set to "100"
When an external process holds "fcntl.flock(LOCK_EX)" on "<log_dir>/.obs.lock" while "observation_log_tools.py close 150 --resolution 'Closed concurrently' --log-dir <log_dir>" starts, then releases the lock while 12 parallel subprocesses invoke "observation_log_tools.py next-id --log-dir <log_dir>" concurrently
Then "archive/.id-floor" remains "100" until the external lock is released, all 13 subprocesses exit with code 0, the sorted list of 12 next-id stdout tokens contains 12 strictly unique 4-digit IDs >= "0151", and "archive/.id-floor" equals the maximum issued ID ("162") without dropping below any issued ID

Scenario: [KFHM-ST-02] [Tier C - Integration] --complete untracks both committed and staged-dirty force-added gitignored state and log files via git check-ignore --no-index and git rm -f --cached
Given a temporary git repository whose ".gitignore" ignores ".devtool/state/" and ".devtool/logs/", where ".devtool/state/idx_epic.md" and ".devtool/logs/events_idx_epic.jsonl" were force-added ("git add -f") and committed, and ".devtool/state/idx_epic.md" was subsequently force-staged with content "v2" and modified on disk to "v3" alongside tracked "README.md"
When "resume_context.py --complete idx_epic 'Untrack ignored index ghosts' --no-sync-title" runs
Then the command exits with code 0, archives the "v3" working-tree content of "idx_epic.md" and "events_idx_epic.jsonl" into ".devtool/archive/", removes both paths from the Git index ("git ls-files -- .devtool/state/ .devtool/logs/" outputs empty string), and leaves "README.md" tracked in the Git index

Scenario: [KFHM-ST-03] [Tier C - Integration] Recording and revoking Gate 1 and Gate 2 inside a linked non-slot worktree leaves the parent checkout clean
Given a clean primary git repository on branch "main" with a committed ".gitignore" ignoring ".devtool/state/", ".devtool/logs/", and ".devtool/.memory.lock", and a linked worktree at "<tmp>/wt_epic" on branch "epic/wt_test"
When "resume_context.py --gate 1 --epic wt_test --approved 'Spec approved for wt_test' --confirm-text 'Approve Gate 1 spec'" and "--gate 2 --epic wt_test --approved 'Tasks confirmed'" and "--revoke-gate 2 --epic wt_test" run with cwd set to "<tmp>/wt_epic"
Then every command exits with code 0, "git status --porcelain -uall" in the primary repository remains completely empty, "<tmp>/wt_epic/.devtool/GATE_LEDGER.md" records Gate 1 and omits revoked Gate 2, and "--check-gate 1 --epic wt_test" exits with code 0 from both the worktree and primary repository

Scenario: [KFHM-ST-04] [Tier C - Integration] End-to-end d3nexus obs-next-id creation and resume-context --close-obs archival advance .id-floor monotonically
Given a temporary "skill-observations/" workspace pointed to by "D3NEXUS_OBS_DIR" whose "observation-log/archive/.id-floor" is "50"
When "./bin/d3nexus obs-next-id" mints ID "0051", a valid file "0051-end-to-end-item.md" is written into "observation-log/", and "./bin/d3nexus resume-context --close-obs 51 --obs-resolution 'Resolved in Stage 4'" runs
Then both CLI commands exit with code 0, "0051-end-to-end-item.md" moves to "observation-log/archive/0051-end-to-end-item.md" with "status: actioned", and "archive/.id-floor" remains >= 51
```

## 4. Architecture and Isolation Scenarios (AR)

```gherkin
Scenario: [KFHM-AR-01] [Tier C - Integration] Charter scaffolding and test fixtures stay strictly confined to pytest tmp_path live-store sentinel boundaries
Given a temporary git repository under pytest "tmp_path" and pre-run directory snapshots of the kit checkout's ".devtool/state/" and simulated host "REAL_HOME"
When "project_charter.py init --repo <tmp_repo>", "project_charter.py validate --repo <tmp_repo>", and "project_charter.py show --repo <tmp_repo> --json" execute
Then all three commands exit with code 0, write only inside "<tmp_repo>/.agents/config/charter.json", and leave the kit checkout's ".devtool/state/" and host "REAL_HOME" snapshots unchanged

Scenario: [KFHM-AR-02] [Tier C - Integration] _untrack_if_ignored refuses to untrack non-ignored tracked files, already-untracked ignored files, or paths outside .devtool/state and .devtool/logs
Given a temporary git repository with tracked non-ignored files "README.md" and ".devtool/PROJECT_LEDGER.md", plus an untracked gitignored file ".devtool/state/untracked_epic.md"
When "resume_context._untrack_if_ignored" is called on "README.md", ".devtool/PROJECT_LEDGER.md", and ".devtool/state/untracked_epic.md"
Then all three calls return False and "git ls-files" still contains both "README.md" and ".devtool/PROJECT_LEDGER.md"

Scenario: [KFHM-AR-03] [Tier C - Integration] Subprocess pytest and test_lifecycle_runner._init_git_repo under hostile GIT_DIR and GIT_WORK_TREE never mutate sentinel .git/config
Given a sentinel git repository at "<tmp>/sentinel_repo" configured with "user.name" equal to "Sentinel Owner" and raw ".git/config" bytes B0, plus an empty directory "<tmp>/child"
When a child pytest process and a direct "python3 -c 'from pathlib import Path; import tests.test_lifecycle_runner as m; d = Path(\"<tmp>/child\"); d.mkdir(parents=True, exist_ok=True); m._init_git_repo(d)'" subprocess run from the repo root with "GIT_DIR=<tmp>/sentinel_repo/.git" and "GIT_WORK_TREE=<tmp>/sentinel_repo" in their inherited environment
Then both child processes exit with code 0 and "<tmp>/sentinel_repo/.git/config" bytes equal B0 verbatim with "user.name" still equal to "Sentinel Owner"

Scenario: [KFHM-AR-04] [Tier C - Integration] hooks/session-start degrades non-fatally and d3nexus doctor preserves its 5-check contract when D3NEXUS_OBS_DIR is missing
Given a healthy temporary repository on branch "main" and "D3NEXUS_OBS_DIR" set to "<tmp>/missing_shared_obs"
When "bash hooks/session-start" (with "CLAUDE_PLUGIN_ROOT" set) and "./bin/d3nexus doctor --repo <repo> --base main --json" execute
Then "hooks/session-start" exits with code 0 and emits valid JSON omitting the "task-observer log (pinned):" block
And "d3nexus doctor" exits with code 0 and reports "passed" equal to 5, "failed" equal to 0, and "verdict" starting with "DOCTOR: status=ok passed=5"
```

## 5. Fault Resilience and Error-Handling Scenarios (FR)

```gherkin
Scenario: [KFHM-FR-01] [Tier C - Integration] obs-search, obs-close, and obs-next-id fail exit 2 with distinct diagnostics and zero phantom directories when D3NEXUS_OBS_DIR root or observation-log/ is missing
Given a temporary git repository containing a valid repo-local "skill-observations/observation-log/0001-local.md", path A "<tmp>/missing_root" that does not exist, and path B "<tmp>/root_without_child" that exists as an empty directory without "observation-log/"
When "obs-search", "obs-close", and "obs-next-id" run from inside that repository first with "D3NEXUS_OBS_DIR=<path A>" and then with "D3NEXUS_OBS_DIR=<path B>"
Then all six invocations exit with code 2 without falling back to the repo-local "0001-local.md"
And stderr for path A contains "invalid D3NEXUS_OBS_DIR (root directory not found)", stderr for path B contains "invalid D3NEXUS_OBS_DIR (missing 'observation-log/' subdirectory)", "<path A>" still does not exist on disk, and "<path B>/observation-log" still does not exist on disk

Scenario: [KFHM-FR-02] [Tier C - Integration] Multi-byte UTF-8 emoji and CJK state files (~16 KB) truncate cleanly at <= 4096 UTF-8 bytes without split codepoints while preserving Next Immediate Step
Given a repository whose ".devtool/state/utf8_epic.md" follows canonical "# Active Epic: utf8_epic" format containing 18 KB of 4-byte emoji and 3-byte CJK decision lines under "## Recent Decisions Locked:" plus "- Kiểm tra bước kế tiếp 🚀" under "## Next Immediate Step:"
When "resume_context.py --compact --no-sync-title --epic utf8_epic" runs
Then the command exits with code 0, stdout decodes cleanly as valid UTF-8 with byte length <= 4096, and stdout contains "- Kiểm tra bước kế tiếp 🚀"

Scenario: [KFHM-FR-03] [Tier C - Integration] Session-scoped conftest Git-env cleanup allows explicit in-test monkeypatch.setenv(GIT_DIR) overrides and restores original environment on teardown
Given a child pytest run invoked with "GIT_NAMESPACE=outer_ns" in its startup environment executing two tests where test 1 uses "monkeypatch.setenv('GIT_DIR', '<custom_git_dir>')" and test 2 inspects "os.environ.get('GIT_DIR')"
Then test 1 observes "os.environ['GIT_DIR'] == '<custom_git_dir>'", test 2 observes "'GIT_DIR' not in os.environ", and the session teardown hook restores "GIT_NAMESPACE" to "outer_ns" cleanly without error

Scenario: [KFHM-FR-04] [Tier C - Integration] d3nexus resume-context --complete --close-obs aborts with exit 2 before rotating epic state when D3NEXUS_OBS_DIR is invalid
Given a temporary git repository with active state file ".devtool/state/abort_epic.md" and "D3NEXUS_OBS_DIR" pointing to "<tmp>/nonexistent_obs_root"
When "./bin/d3nexus resume-context --complete abort_epic 'Done' --close-obs 42 --no-sync-title" runs against that repository
Then the command exits with code 2, stderr contains "invalid D3NEXUS_OBS_DIR (root directory not found)", and ".devtool/state/abort_epic.md" remains unarchived in ".devtool/state/"
```
