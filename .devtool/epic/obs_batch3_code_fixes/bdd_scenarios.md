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

Scenario: [OB3-HP-02] [Tier C - Integration] Round 2 review above diff-limit preserves Round 1 findings and skips unexecuted task row Needs
  Given an epic with a completed Round 1 review record containing findings and decisions and a Round 2 revision diff exceeding --diff-limit
  When run_external_review.py builds the Round 2 prompt and collects pre-check Needs for tasks containing MEASURE or unexecuted RED-only rows
  Then the Round 2 prompt retains the Round 1 findings table and decisions, prints a warning, includes the git diff command, and records Scope: full (diff over the limit)
  And _collect_required_task_needs omits env variables referenced only by MEASURE rows or unexecuted task rows not invoked by HLD Integration results

Scenario: [OB3-HP-03] [Tier C - Integration] Claude headless worker dispatch forces auto-memory off and redacts profile names in persisted dispatch logs
  Given a project with a Claude persona binding, default headless_flags, and an inherited CLAUDE_CODE_DISABLE_AUTO_MEMORY="0"
  When agy_dispatch builds the launch environment for a headless Claude worker and writes dispatch log headers and chunks containing a synthetic host profile name
  Then CLAUDE_CODE_DISABLE_AUTO_MEMORY is forced to "1" regardless of D3NEXUS_PAGER_GUARD and build_dispatch_argv preserves existing headless_flags untouched
  And persisted dispatch log files mask host profile names to <profile> across headers, chunks, and trailer lines

Scenario: [OB3-HP-04] [Tier C - Integration] Visual companion choice() writes to events file and prerequisite (new) paths plus Gate 5 merge-landed state pass
  Given a running visual companion server.cjs and a client invoking window.brainstorm.choice("alpha")
  When the WebSocket message arrives at server.cjs
  Then the server appends a JSON line containing choice="alpha" to the session events file
  And check_task_contract.py --design accepts a (new) file inside a directory created by a prerequisite epic in prereq_files
  And back_pressure.py treats an epic without an HLD as landed only when GATE_LEDGER holds an active merge-or-landed Gate 5 row strictly after its last Gate 4 row

Scenario: [OB3-HP-05] [Tier C - Integration] Ancestor Condition 5 inspects each intervening commit and sweep-observations reuses evidence-based outside-commit classification
  Given an epic task with RED recorded on an ancestor commit and intervening commits inspected individually against task Allowed files
  When evaluate_done_gate checks Condition 5 with unchanged RED rows
  Then Condition 5 passes when no intervening commit touched Allowed files and rejects a modify-then-revert sequence on an Allowed file
  And manage_worker_pool.py sweep-observations --list reuses evidence-based commit ownership to print outside commits (including misleadingly titled fix commits) above unswept observations

Scenario: [OB3-HP-06] [Tier C - Integration] Kit root ruff.toml pins deterministic lint settings and shared changelog helper survives release rename
  Given the tracked ruff.toml at repository root in an isolated HOME with no user ruff config
  When ruff check and ruff format --check run against the registered Python scope and tests/_changelog_helper.py searches CHANGELOG.md
  Then ruff exits 0 using line-length 88 and E4/E7/E9/F rules identically across isolated and host HOME
  And the shared changelog helper locates the epic entry whether its heading is "## Unreleased" or a version heading "## 1.50.0"
```

## 2. Edge Cases (`EC`)

```gherkin
Scenario: [OB3-EC-01] [Tier C - Integration] check_exposure.py keeps pre-existing baseline E3 as WARN while failing on newly added diff or staged lines including ++ prefixes
  Given a git repository with a pre-existing committed file containing a synthetic host profile folder name
  When check_exposure.py runs on unchanged files it emits WARN E3 and exits 0
  And when a new staged or branch-diff hunk line (including a source line starting with "++ " rendered as "+++ ") introduces that profile folder name check_exposure.py --staged or --base emits an E3 finding and exits 1

Scenario: [OB3-EC-02] [Tier C - Integration] Reviewer sandbox strips NODE_OPTIONS preload and loader aliases while preserving safe flags and caller pre-check env
  Given a caller environment with NODE_OPTIONS="--require /tmp/scratch/preload.cjs --experimental-loader=/tmp/scratch/ldr.mjs --max-old-space-size=4096"
  When reviewer_sandbox.clean_environment prepares the environment for a sandboxed Node reviewer
  Then --require, -r, --import, --loader, and --experimental-loader entries (separate and equals forms) are removed while --max-old-space-size=4096 remains
  And when NODE_OPTIONS contains only preload or loader flags NODE_OPTIONS is omitted from the reviewer environment

Scenario: [OB3-EC-03] [Tier C - Integration] back_pressure.py handles non-landing, revoked, timestamp-tied Gate 5 rows and prints no HLD reason
  Given a gate ledger with an active Gate 4 row for a plan-only epic lacking a valid merge-or-landed Gate 5 row strictly after Gate 4 (including non-landing text, revoked Gate 5, or earlier tied timestamp)
  When back_pressure.py computes awaiting epics and formats its status output
  Then the epic remains counted as awaiting with the explicit reason "(no HLD, no Gate 5 row)"

Scenario: [OB3-EC-04] [Tier C - Integration] run_task_checks.py red --hold-back preserves index state and recovers on failure or SIGTERM
  Given a worktree with partially staged files, staged additions, and untracked files passed to red --hold-back
  When run_task_checks.py red --hold-back executes RED or receives SIGTERM or encounters a restoration failure
  Then git index entries and file modes remain untouched while worktree bytes are held back via a recoverable backup manifest
  And all files are restored with matching SHA-256 digests on normal exit or SIGTERM while failed restoration retains the backup directory and manifest
```

## 3. State Transitions (`ST`)

```gherkin
Scenario: [OB3-ST-01] [Tier C - Integration] Shared dirty checkout refusal names linked worktree recovery while preserving existing refusal prefix
  Given a git checkout containing an uncommitted non-bookkeeping file from another session
  When run_external_review.py run --kind principal executes on that checkout
  Then it exits 2 with stderr starting with "commit or stash your changes before a review:"
  And stderr includes actionable linked-worktree recovery guidance pointing to a clean linked worktree at HEAD

Scenario: [OB3-ST-02] [Tier C - Integration] lifecycle_runner runs quota gate without redirect_stdout, stops on auth_expired, and parses raw-newline plan JSON
  Given lifecycle_runner running _invoke_quota_gate concurrently with worker stdout prints, receiving auth_expired from dispatch, and decoding a fenced JSON block containing raw newlines in plan_markdown
  When the runner evaluates quotas, handles dispatch failure, and extracts the subagent JSON summary
  Then worker stdout is never swallowed, auth_expired triggers the checkpoint/halt branch, and strict=False recovers the multiline plan_markdown cleanly
```

## 4. Architectural and Contract Rules (`AR`)

```gherkin
Scenario: [OB3-AR-01] [Tier C - Integration] Loading kit modules from temporary worktrees preserves sys.path and loads origin-accurate modules across two worktrees
  Given a test process that loads kit modules (audit_epic, run_task_checks, prove_epic_tests, sync_task_status, run_scenarios) from temporary worktree A and then temporary worktree B
  When each import or helper invocation finishes
  Then no temporary worktree directory remains in sys.path and worktree B loads modules whose __file__ originates from worktree B rather than cached worktree A modules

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
