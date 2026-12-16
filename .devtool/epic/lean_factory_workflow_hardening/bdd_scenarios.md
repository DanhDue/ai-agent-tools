# Lean Factory Workflow Hardening and Operational Tooling BDD Scenarios

## Table of Contents

- [1. Happy Path Scenarios (HP)](#1-happy-path-scenarios-hp)
- [2. Edge Case and Boundary Scenarios (EC)](#2-edge-case-and-boundary-scenarios-ec)
- [3. State Transition Scenarios (ST)](#3-state-transition-scenarios-st)
- [4. Architecture and Isolation Scenarios (AR)](#4-architecture-and-isolation-scenarios-ar)
- [5. Fault Resilience and Error-Handling Scenarios (FR)](#5-fault-resilience-and-error-handling-scenarios-fr)

## 1. Happy Path Scenarios (HP)

```gherkin
Scenario: [LFWH-HP-01] [Tier C - Integration] Unified task-review policy gates on 4 high-risk labels and >2 production modules while excluding ordinary Markdown docs
Given a git repository with no charter or with a charter whose "behaviour_doc_paths" is ["skills/**/*.md"]
When "needs_task_review" evaluates a "standard" task modifying ["scripts/a.py", "scripts/b.py", "README.md", "CHANGELOG.md"] with labels ["cli", "acceptance"]
Then "count_non_test_production_modules" returns ["scripts/a.py", "scripts/b.py"] and "needs_task_review" returns False
When "needs_task_review" evaluates a "standard" task modifying ["scripts/a.py"] with label "security" or modifying ["scripts/a.py", "scripts/b.py", "skills/dev-config/SKILL.md"] under that charter
Then "needs_task_review" returns True in both cases

Scenario: [LFWH-HP-02] [Tier C - Integration] LifecycleRunner clamps external review idle-timeout to at least 1800s and bootstraps sys.path
Given a LifecycleRunner configured with "idle_timeout_seconds" equal to 600.0 executing "step_principal_review" and "step_cross_model_review" against a stubbed "run_external_review.py"
When the runner constructs and invokes the "run_external_review.py run" subprocess commands
Then both captured argv lists pass "--idle-timeout" followed by "1800.0" (and preserve custom values above 1800.0 such as "2400.0")
And importing "lifecycle_runner.py" in a fresh Python interpreter without "PYTHONPATH" includes "skills/dev-implementation/resources/scripts" on "sys.path"

Scenario: [LFWH-HP-03] [Tier C - Integration] Stack-aware charter init generates matched globs across Rust, Python, and Flutter layouts and check-tasks renders charter tier and back-pressure
Given three temporary git repositories shaped like Rust+Web ("Cargo.toml", "crates/core/Cargo.toml", "migrations/001.sql", "shared-contracts/api.md"), Python ("pyproject.toml", "alembic.ini", "migrations/v1.py"), and Flutter ("pubspec.yaml", "packages/native_security/lib/pin.dart", "android/app/build.gradle")
When "project_charter.py init --repo <repo>" runs on each repository
Then each repository receives ".agents/config/charter.json" with "tier" equal to "client-production", "parse_charter" succeeds, and every emitted glob in "load_bearing_paths" matches at least one tracked file in that repository
And running "check_tasks.py" against the repository prints "Charter: tier=client-production | Back-Pressure: ok (0/3)"

Scenario: [LFWH-HP-04] [Tier C - Integration] d3nexus doctor passes in under 2 seconds on a healthy repository and prints the canonical DOCTOR verdict line
Given a clean git repository on branch "main" with a valid ".agents/config/charter.json" ("tier": "oss"), a valid ".agents/quality/python-quality.json", cross-family review providers configured, and zero stale worktrees or state ghosts
When "scripts/doctor.py --repo <repo> --base main" and "scripts/doctor.py --repo <repo> --base main --json" run
Then both invocations finish in under 2.0 seconds with exit code 0
And text output contains "[OK] charter:", "[OK] quality_manifests:", "[OK] workspace_hygiene:", "[OK] base_branch:", "[OK] review_and_quota:", and ends with "DOCTOR: status=ok passed=5 warned=0 failed=0 tier=oss base=main"

Scenario: [LFWH-HP-05] [Tier C - Integration] d3nexus tune identifies Comprehension Drift hotspots and computes ADR 0002 two-round telemetry without mutating the repository
Given a git repository with 4 landed epic milestones in ".devtool/PROJECT_LEDGER.md" where "scripts/hot_engine.py" changed in 3 epics without any "docs/**" or HLD Maintenance Map edit, and 3 completed ".devtool/epic/*/review_results.md" files recording 2-round convergence with "Position: concerns" and zero Critical escapes
When "scripts/tune_lifecycle.py --repo <repo> --epics 4 --drift-threshold 3" runs
Then the command exits with code 0, leaves "git status --porcelain -uall" completely empty, lists "scripts/hot_engine.py" with epic touch count 3 under Comprehension Drift, reports "avg_code_rounds" <= 2.0 and "unbacked_oppose_rate" equal to 0.0, and ends with "TUNE: status=attention epics_analyzed=4 drift_hotspots=1"

Scenario: [LFWH-HP-06] [Tier C - Integration] bin/d3nexus dispatches charter, doctor, and tune subcommands in alphabetical registry order and Section 51 suites register in scripts/verify.sh
Given the kit checkout with "bin/d3nexus" and "scripts/verify.sh"
When "./bin/d3nexus --help", "./bin/d3nexus charter show --json", "./bin/d3nexus doctor --base main --json", and "./bin/d3nexus tune --epics 3 --json" run against an isolated temp repository
Then "SUBCOMMANDS" keys in "bin/d3nexus" are strictly sorted alphabetically and include "charter", "doctor", and "tune"
And all three CLI subcommands exit with code 0 and valid JSON payloads, and Section "51" of "scripts/verify.sh" lists all six "tests/test_lfwh_*.py" integration suites
```

## 2. Edge Case and Boundary Scenarios (EC)

```gherkin
Scenario: [LFWH-EC-01] [Tier C - Integration] Explicit review_tier skip suppresses routine count/label review unless deviations_from_task is non-empty while runtime coercion handles empty or legacy values without raising
Given a task with "review_tier" equal to "skip", labels ["architecture"], and 4 changed Python modules
When "needs_task_review" runs with empty "deviations_from_task" versus with "deviations_from_task" equal to ["changed CLI flag fallback"], and with "review_tier" equal to "" or "#not-comment" and labels ["#keep"]
Then "needs_task_review" returns False when "deviations_from_task" is empty, True when "deviations_from_task" is non-empty, and False without raising ValueError on "" or "#not-comment"
And "check_task_contract.py" accepts tasks with omitted "review_tier" (defaulting to "standard") as well as "full", "standard", and "skip" (emitting a non-blocking warning when "skip" is paired with a high-risk label)

Scenario: [LFWH-EC-02] [Tier C - Integration] release.sh --local-only stages only release artefacts, preserves dirty .vscode/settings.json and quota_dashboard.html, skips git push, and syncs local plugin clones
Given a hermetic temporary kit repository on branch "main" with a dated "## 1.46.0 — 2026-12-16" section in "CHANGELOG.md", a passing stub "scripts/verify.sh", modified uncommitted ".vscode/settings.json" and "skills/check-quota/resources/dashboard/quota_dashboard.html", a bare remote "origin" instrumented to fail if "git push" runs, and a local plugin clone under "REAL_HOME/antigravity_homes/trananh/.gemini/config/plugins/d3nexus"
When "bash scripts/release.sh 1.46.0 --local-only" executes
Then the command exits with code 0, bumps all four plugin manifests to "1.46.0", creates local commit "[RELEASE] Release 1.46.0" and tags "v1.46.0" and "d3nexus--v1.46.0" without pushing to "origin"
And ".vscode/settings.json" and "skills/check-quota/resources/dashboard/quota_dashboard.html" remain uncommitted in the working tree with their exact pre-release edits intact, while the local plugin clone's "plugin.json" updates to "1.46.0"

Scenario: [LFWH-EC-03] [Tier C - Integration] dev_config.py quota-check preserves quota_line verbatim while surfacing 5H and 7D reset timestamps in JSON and text output
Given a temporary project and isolated "REAL_HOME" where the quota fetcher returns 5-hour fraction 0.85 with "resets_at" "2026-12-16T15:00:00Z" and 7-day fraction 0.78 with "resetTime" "2026-12-20T00:00:00Z"
When "dev_config.py quota-check --json" and "dev_config.py quota-check" run
Then the JSON persona entry preserves "quota_line" equal to "5H=85.0% 7D=78.0%" and includes "resets" with keys "5h" and "7d" populated
And plain-text stdout includes "resets:" alongside the persona status while a payload without reset fields emits "resets" equal to {} and no "resets:" text suffix

Scenario: [LFWH-EC-04] [Tier C - Integration] d3nexus doctor warns on stale Done .devtool/state ghosts, orphan .worktrees directories, and absent charters without failing exit code
Given a git repository with no charter, an unregistered directory ".worktrees/orphan_slot", and ".devtool/state/old_epic.md" whose ".devtool/epic/old_epic/old_epic.md" HLD has "- **Status**: Done"
When "scripts/doctor.py --repo <repo> --base main --json" runs
Then the command exits with code 0, reports overall "status" equal to "warn", and lists "orphan_slot" and "old_epic.md" inside "workspace_hygiene" warnings

Scenario: [LFWH-EC-05] [Tier C - Integration] d3nexus tune handles empty or pre-ADR-0002 repositories gracefully and skips *.vi.md files
Given a git repository with zero completed epics (or only legacy pre-Position review files and a "*.vi.md" mirror file)
When "scripts/tune_lifecycle.py --repo <repo> --json" runs
Then the command exits with code 0, never opens or counts any "*.vi.md" file, reports "drift_hotspots" equal to [], and emits "TUNE: status=ok epics_analyzed=0 drift_hotspots=0 recommendations=0"

Scenario: [LFWH-EC-06] [Tier C - Integration] Synchronized skill and reference documentation stays strictly within UTF-8 byte and word budgets
Given the updated skill and reference files in the kit repository
When document lint, link resolution, and word/byte budget assertions run across "rules/CRITICAL_RULES.md", "skills/dev-designer/SKILL.md", "skills/dev-lifecycle/SKILL.md", "skills/dev-lifecycle/references/orchestration-roles.md", "skills/dev-lifecycle/references/project-charter.md", "skills/dev-config/SKILL.md", "skills/check-tasks/SKILL.md", and "README.md"
Then "rules/CRITICAL_RULES.md" is <= 8192 bytes, "skills/dev-designer/SKILL.md" is <= 22528 bytes, "skills/dev-lifecycle/SKILL.md" is <= 2500 words, "dev-designer/SKILL.md" lists the canonical 4 high-risk labels, and "check_document.py" reports 0 findings
```

## 3. State Transition Scenarios (ST)

```gherkin
Scenario: [LFWH-ST-01] [Tier C - Integration] resume_context.py --complete with --workspace-root writes PROJECT_LEDGER.md and superpowers status inside the linked worktree while keeping parent checkout clean
Given a primary git repository on "main" with a linked epic/feature worktree at ".worktrees/demo_feature" containing "docs/superpowers/plans/2026-12-16-demo-feature.md"
When "python3 scripts/resume_context.py --workspace-root <worktree_path> --complete demo_feature 'Shipped demo feature'" runs from outside the worktree
Then "<worktree_path>/.devtool/PROJECT_LEDGER.md" contains the appended "demo_feature" milestone and "<worktree_path>/docs/superpowers/plans/2026-12-16-demo-feature.md" is stamped completed
And "git -C <primary_repo> status --porcelain" reports zero modified or untracked tracked-ledger files on "main"

Scenario: [LFWH-ST-02] [Tier C - Integration] Gate and checkpoint state transitions record non-blocking cached quota snapshots into epic heartbeats
Given an isolated "REAL_HOME" containing a populated "REAL_HOME/.devtool/state/.session_store.db" SQLite "session_store" record and an active epic repository
When "resume_context.py --gate 2 --epic demo_epic --approved 'Tasks locked'" and "resume_context.py --checkpoint wave_merged --epic demo_epic" run
Then ".devtool/state/demo_epic.heartbeat.json" records a "quota_snapshot" dictionary with cached fraction and reset fields read via "dev_config.extract_cached_quota_snapshot" without spawning any network or CLI subprocess

Scenario: [LFWH-ST-03] [Tier C - Integration] d3nexus doctor transitions base_branch check from warn to fail when back-pressure stops on client-production
Given a git repository on tier "client-production" with "max_epics_awaiting_finish" equal to 1 and one unfinished Gate-4-approved epic in ".devtool/GATE_LEDGER.md"
When "scripts/doctor.py --repo <repo> --base main" runs before and after that awaiting epic's HLD Status transitions to "Done"
Then the first run exits with code 1 and "DOCTOR: status=fail" citing back-pressure stop on "base_branch", and the second run exits with code 0 and "DOCTOR: status=ok"

Scenario: [LFWH-ST-04] [Tier C - Integration] d3nexus tune transitions recommendation from HOLD to TIGHTEN when unbacked oppose rate exceeds 20% or a Round 2 regression appears
Given a repository whose completed "review_results.md" records initially have 0 unbacked "Position: oppose" rounds and 0 "[NEW_REGRESSION]" items, and then gain 2 of 5 epics with unbacked "Position: oppose" (40%) plus 1 "[NEW_REGRESSION]" finding
When "scripts/tune_lifecycle.py --repo <repo> --epics 5 --json" runs before and after adding those review records
Then the initial run emits status "ok" with zero "TIGHTEN" recommendations, and the second run transitions to status "attention" with explicit "TIGHTEN" recommendations referencing "unbacked_oppose_rate" and "round2_new_regressions"
```

## 4. Architecture and Isolation Scenarios (AR)

```gherkin
Scenario: [LFWH-AR-01] [Tier C - Integration] Temporary fixtures stay strictly inside tmp_path and behaviour_doc_paths alters module counting deterministically
Given a pytest "tmp_path" environment overriding "HOME" and "REAL_HOME" and two repositories (Repo A with no charter; Repo B with "behaviour_doc_paths": ["skills/**/*.md", "rules/**/*.md"])
When "count_non_test_production_modules" evaluates ["scripts/x.py", "skills/a/SKILL.md", "rules/r.md", "skills/a/SKILL.vi.md", ".devtool/epic/e/e.md"] in Repo A and Repo B
Then all resolved paths remain strictly inside "tmp_path", Repo A returns ["scripts/x.py"], and Repo B returns ["scripts/x.py", "skills/a/SKILL.md", "rules/r.md"] (never counting "*.vi.md" or ".devtool/**")

Scenario: [LFWH-AR-02] [Tier C - Integration] Worktree kit isolation prepends <cwd>/bin to PATH across both agy_dispatch and ModelDispatcher non-pool execution only for kit worktrees
Given a simulated kit worktree containing "<wt>/bin/d3nexus" and "<wt>/scripts/resume_context.py" and a simulated consumer repository containing "<consumer>/bin/d3nexus" without "scripts/resume_context.py"
When "agy_dispatch._isolate_launch_env" and "lifecycle_runner.ModelDispatcher.dispatch" build child environments for "<wt>" versus "<consumer>"
Then for "<wt>" both child environments have "<wt>/bin" as the first "PATH" entry and "D3NEXUS_KIT" equal to "<wt>", whereas for "<consumer>" neither "<consumer>/bin" nor "D3NEXUS_KIT" is injected

Scenario: [LFWH-AR-03] [Tier C - Integration] d3nexus tune operates strictly read-only on repositories and never writes files or acquires exclusive state locks
Given a git repository whose files and ".devtool/" directory permissions disallow writes (read-only directory mode)
When "scripts/tune_lifecycle.py --repo <repo> --epics 5" executes
Then the command succeeds with exit code 0 and produces its complete "TUNE:" report without raising "PermissionError"

Scenario: [LFWH-AR-04] [Tier C - Integration] All new CLI modules use Python standard library only and pass static architecture and reachability gates
Given "scripts/_task_review_policy.py", "scripts/project_charter.py", "scripts/doctor.py", "scripts/tune_lifecycle.py", and "bin/d3nexus"
When AST import inspection and "bash scripts/verify.sh --static-only --quiet" (with "VERIFY_SH_ACTIVE=1") execute
Then none of the modules imports third-party packages outside Python's standard library and kit siblings, and static verification exits with code 0
```

## 5. Fault Resilience and Error-Handling Scenarios (FR)

```gherkin
Scenario: [LFWH-FR-01] [Tier C - Integration] check_task_contract.py rejects invalid review_tier values in task frontmatter with exit code 1
Given a task markdown contract whose YAML frontmatter declares 'review_tier: "urgent"' (or an empty 'review_tier: ""')
When "check_task_contract.py --design --hld <hld> --tasks <task>" runs
Then the command exits with code 1 and stdout reports "<task_stem>:frontmatter: review_tier" naming the allowed values "full, standard, skip"

Scenario: [LFWH-FR-02] [Tier C - Integration] d3nexus charter init refuses to overwrite an existing charter without --force and rejects invalid --tier values with exit code 2
Given a repository that already contains ".agents/config/charter.json"
When "project_charter.py init --repo <repo>" runs without "--force", and when "project_charter.py init --repo <repo> --tier enterprise --force" runs
Then both commands exit with non-zero error codes (exit 2 on existing file without "--force"; exit 1 or 2 on invalid tier) and the existing ".agents/config/charter.json" bytes remain unchanged

Scenario: [LFWH-FR-03] [Tier C - Integration] d3nexus doctor exits 1 when quality manifests contain unresolved placeholders or malformed JSON or when load-bearing charter lacks cross-family reviewers
Given a repository with a load-bearing charter where ".agents/quality/python-quality.json" contains a "TODO" placeholder command (or malformed JSON) and "review.provider_priority" has zero cross-family providers
When "scripts/doctor.py --repo <repo> --base main" runs
Then the command exits with code 1, marks both "quality_manifests" and "review_and_quota" as "[FAIL]", and prints "DOCTOR: status=fail"

Scenario: [LFWH-FR-04] [Tier C - Integration] doctor, charter, and tune reject invalid CLI flags cleanly with exit code 2 without tracebacks
Given invalid invocations "d3nexus doctor --base ''", "d3nexus charter init --max-awaiting 0", and "d3nexus tune --epics 0"
When each command runs as a subprocess
Then each command exits with code 2 and prints a concise error message to stderr with zero unhandled Python tracebacks
```
