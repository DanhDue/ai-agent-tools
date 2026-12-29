# BDD Scenarios: Batch 3 Observations Targeted Code Fixes (`obs_batch3_code_fixes`)

## Table of Contents

- [1. Happy Path (`HP`)](#1-happy-path-hp)
- [2. Edge Cases (`EC`)](#2-edge-cases-ec)
- [3. State Transitions (`ST`)](#3-state-transitions-st)
- [4. Architectural and Contract Rules (`AR`)](#4-architectural-and-contract-rules-ar)
- [5. Failure and Recovery (`FR`)](#5-failure-and-recovery-fr)

## 1. Happy Path (`HP`)

```gherkin
Scenario: [OB3-HP-01] [Tier C - Integration] Evidence output_tail masks host profile names while output_sha256 hashes raw bytes and rebind accepts disposition records
  Given a temporary git repository with a synthetic host profile folder under REAL_HOME/antigravity_homes/
  When run_task_checks.py records a verification row whose command prints a path containing that profile folder name
  Then the saved evidence JSON masks the profile folder name to <profile> inside output_tail while output_sha256 equals the SHA-256 of the raw command output bytes
  And committing only .devtool/epic/<slug>/review_observation_dispositions.jsonl after a passing Gate 4 receipt returns rebound=true from verify_polyglot_registry.py --rebind-if-code-unchanged

Scenario: [OB3-HP-02] [Tier C - Integration] Round 2 review above diff-limit preserves Round 1 findings and skips MEASURE row Needs
  Given an epic with a completed Round 1 review record containing findings and decisions and a Round 2 revision diff exceeding --diff-limit
  When run_external_review.py builds the Round 2 prompt and collects pre-check Needs for tasks containing a MEASURE row
  Then the Round 2 prompt retains the Round 1 findings table and decisions, prints a warning, includes the git diff command, and records Scope: full (diff over the limit)
  And _collect_required_task_needs omits env variables referenced exclusively by MEASURE rows

Scenario: [OB3-HP-03] [Tier C - Integration] Claude headless worker dispatch disables auto-memory via environment without altering headless_flags
  Given a project with a Claude persona binding and default headless_flags
  When agy_dispatch builds the launch environment for a headless Claude worker
  Then CLAUDE_CODE_DISABLE_AUTO_MEMORY is set to "1" in the child environment
  And persona_config.build_dispatch_argv preserves existing headless_flags untouched

Scenario: [OB3-HP-04] [Tier C - Integration] Visual companion choice() writes to events file and prerequisite (new) paths plus Gate 5 landed state pass
  Given a running visual companion server.cjs and a client invoking window.brainstorm.choice("alpha")
  When the WebSocket message arrives at server.cjs
  Then the server appends a JSON line containing choice="alpha" to the session events file
  And check_task_contract.py --design accepts a (new) file inside a directory created by a prerequisite epic in prereq_files
  And back_pressure.py treats an epic without an HLD as landed when GATE_LEDGER holds an active Gate 5 row after its last Gate 4 row

Scenario: [OB3-HP-05] [Tier C - Integration] Ancestor Condition 5 accepts non-overlapping commits and sweep-observations lists out-of-task commits
  Given an epic task with RED recorded on an ancestor commit and intervening commits touching none of the task Allowed files
  When evaluate_done_gate checks Condition 5 with unchanged RED rows
  Then Condition 5 passes without requiring a redundant RED run
  And manage_worker_pool.py sweep-observations --list prints commits outside tasks with short SHA and subject above unswept observations

Scenario: [OB3-HP-06] [Tier C - Integration] Kit root ruff.toml pins deterministic lint settings and shared changelog helper survives release rename
  Given the tracked ruff.toml at repository root in an isolated HOME with no user ruff config
  When ruff check and ruff format --check run against the registered Python scope and tests/_changelog_helper.py searches CHANGELOG.md
  Then ruff exits 0 using line-length 88 and E4/E7/E9/F rules identically across isolated and host HOME
  And the shared changelog helper locates the epic entry whether its heading is "## Unreleased" or a version heading "## 1.50.0"
```

## 2. Edge Cases (`EC`)

```gherkin
Scenario: [OB3-EC-01] [Tier C - Integration] check_exposure.py keeps pre-existing baseline E3 as WARN while failing on newly added diff or staged lines
  Given a git repository with a pre-existing committed file containing a synthetic host profile folder name
  When check_exposure.py runs on unchanged files it emits WARN E3 and exits 0
  And when a new staged or branch-diff line introduces that profile folder name check_exposure.py --staged or --base emits an E3 finding and exits 1

Scenario: [OB3-EC-02] [Tier C - Integration] Reviewer sandbox strips NODE_OPTIONS preload flags while preserving safe flags and caller pre-check env
  Given a caller environment with NODE_OPTIONS="--require /tmp/scratch/preload.cjs --max-old-space-size=4096"
  When reviewer_sandbox.clean_environment prepares the environment for a sandboxed Node reviewer
  Then --require /tmp/scratch/preload.cjs is removed while --max-old-space-size=4096 remains
  And when NODE_OPTIONS contains only preload flags NODE_OPTIONS is omitted from the reviewer environment

Scenario: [OB3-EC-03] [Tier C - Integration] back_pressure.py prints no HLD and no Gate 5 reason for unlanded plan-only epics
  Given a gate ledger with an active Gate 4 row for a plan-only epic that has neither an HLD nor a subsequent Gate 5 row
  When back_pressure.py computes awaiting epics and formats its status output
  Then the epic remains counted as awaiting with the explicit reason "(no HLD, no Gate 5 row)"

Scenario: [OB3-EC-04] [Tier C - Integration] run_task_checks.py red --hold-back handles both tracked-modified and untracked files safely
  Given a worktree with both a modified tracked file and a newly created untracked file passed to red --hold-back
  When run_task_checks.py red --hold-back executes the RED command
  Then the tracked file temporarily reverts to HEAD and the untracked file temporarily moves outside the worktree during RED
  And both files are restored byte-identically with matching SHA-256 digests in try/finally even if RED fails or raises
```

## 3. State Transitions (`ST`)

```gherkin
Scenario: [OB3-ST-01] [Tier C - Integration] Shared dirty checkout refusal names linked worktree recovery while preserving existing refusal prefix
  Given a git checkout containing an uncommitted non-bookkeeping file from another session
  When run_external_review.py run --kind principal executes on that checkout
  Then it exits 2 with stderr starting with "commit or stash your changes before a review:"
  And stderr includes actionable linked-worktree recovery guidance pointing to a clean linked worktree at HEAD

Scenario: [OB3-ST-02] [Tier C - Integration] lifecycle_runner quota gate operates without process-wide redirect_stdout while concurrent threads print
  Given lifecycle_runner running _invoke_quota_gate while a background worker thread concurrently writes lines to sys.stdout
  When the quota gate evaluates persona quotas
  Then worker stdout output is never swallowed into the quota JSON buffer and quota parsing succeeds deterministically
```

## 4. Architectural and Contract Rules (`AR`)

```gherkin
Scenario: [OB3-AR-01] [Tier C - Integration] Loading kit modules from a temporary worktree does not leak temporary directories on sys.path
  Given a test process that imports kit modules (audit_epic, run_task_checks, run_scenarios) from a temporary worktree copy
  When the import or helper invocation finishes
  Then no temporary worktree directory remains appended or prepended in sys.path for subsequent test files

Scenario: [OB3-AR-02] [Tier C - Integration] scripts/verify.sh sec_3 validates cross-file path.md#anchor links using the shared sec_4 heading normalizer
  Given a skill Markdown file linking to another Markdown file with a #fragment anchor
  When the target heading exists sec_3 passes using the identical heading normalizer as sec_4
  And when the target #fragment does not match any heading in the target file sec_3 fails with a non-zero exit code
```

## 5. Failure and Recovery (`FR`)

```gherkin
Scenario: [OB3-FR-01] [Tier C - Integration] Failed reviewer CLI without valid verdict surfaces redacted trailing stderr lines
  Given an external reviewer CLI that exits non-zero with EPERM or ACP initialize failed on stderr and no Verdict line
  When run_external_review.py reports the failed attempt
  Then the runner prints the redacted trailing stderr lines directly beside the non-zero exit error message

Scenario: [OB3-FR-02] [Tier C - Integration] Expired CLI OAuth session on stdout or stderr classifies as auth_expired with login hint
  Given a dispatched worker CLI exiting non-zero with "OAuth session expired and could not be refreshed" on stdout or stderr
  When persona_config.classify_dispatch_failure and agy_dispatch classify the outcome
  Then the dispatch result reports status "auth_expired" (not "task_failure") with the login command hint in reason
  And dev-implementation and dev-config skills document that auth_expired halts via checkpoint without in-session subagent substitution

Scenario: [OB3-FR-03] [Tier C - Integration] setup_quality_check warns when scaffolding Python ruff provider in a repo without ruff config
  Given a Python repository with no ruff.toml, .ruff.toml, or [tool.ruff] section in pyproject.toml
  When scaffold_quality_manifest.py scaffolds python-quality.json with ruff capabilities
  Then it prints a clear warning advising the user to commit a project ruff.toml so lint does not depend on host config
```
