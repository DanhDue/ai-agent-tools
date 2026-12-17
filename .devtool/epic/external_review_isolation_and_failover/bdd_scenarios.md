# External Review Detached Worktree Isolation, OAuth Failover, and Parser Hardening BDD Scenarios

## Table of Contents

- [1. Happy Path Scenarios (HP)](#1-happy-path-scenarios-hp)
- [2. Edge Case and Boundary Scenarios (EC)](#2-edge-case-and-boundary-scenarios-ec)
- [3. State Transition Scenarios (ST)](#3-state-transition-scenarios-st)
- [4. Architecture and Isolation Scenarios (AR)](#4-architecture-and-isolation-scenarios-ar)
- [5. Fault Resilience and Error-Handling Scenarios (FR)](#5-fault-resilience-and-error-handling-scenarios-fr)

## 1. Happy Path Scenarios (HP)

```gherkin
Scenario: [ERIF-HP-01] [Tier C - Integration] review_worktree creates a PID-salted detached worktree and reset_detached_worktree clears staged, committed, and untracked dirtiness without escaping tmp_path
Given a temporary git repository at HEAD commit "<sha>" with an untracked cache directory ".venv" when "seed_caches=True" and a snapshot of the live checkout ".devtool/state/" and simulated "REAL_HOME" directory
When "proof_workspace.review_worktree(repo, 'demo/epic', sha='<sha>', seed_caches=True)" enters, a rogue untracked file ":memory:/scratch.txt", a staged index edit ("git add"), and a rogue commit advancing HEAD inside "ws.path" are created, "proof_workspace.reset_detached_worktree(ws.path, '<sha>', ws.cache_mounts)" runs, and the context manager exits
Then inside the context "ws.path.name" equals "demo-epic-review-<pid>" under "<repo>/.worktrees/", "ws.head_sha" equals "<sha>", and "reset_detached_worktree" restores HEAD to "<sha>" and clean "git status --porcelain -uall" while keeping the seeded ".venv" symlink intact
And after exit "ws.path" no longer exists on disk, "<repo>" has zero untracked or modified files, and the live checkout ".devtool/state/" and simulated "REAL_HOME" snapshot remain byte-identical

Scenario: [ERIF-HP-02] [Tier C - Integration] Monotonic append-only .devtool/GATE_LEDGER.md table rows pass both _bookkeeping_paths and verify_polyglot_registry clean-tree checks
Given a temporary git repository with a committed ".devtool/GATE_LEDGER.md" Markdown table header and one existing Gate 1 row
When a new valid "| 2026-12-17T11:30:00Z | demo_epic | 2 | <sha> | user | Approved |" row is appended to ".devtool/GATE_LEDGER.md" (both unstaged and partially staged with a second valid row appended in the working tree)
Then "_bookkeeping_paths.is_append_only_gate_ledger_change(repo)" returns True in both states
And "verify_polyglot_registry._check_clean_working_tree(repo)" returns "status" equal to "PASS" with zero blocking dirty files

Scenario: [ERIF-HP-03] [Tier C - Integration] fetch_claude_quota and fetch_codex_quota return NEED_LOGIN on HTTP 401 and 403 despite cached utilization
Given a temporary HOME containing ".claude.json" with cached "five_hour" utilization 0.22 and valid local OAuth token fixtures plus a ".codex" auth fixture with cached SQLite rate-limit rows
When "agy_quota.fetch_claude_quota()" and "agy_quota.fetch_codex_quota()" receive "urllib.error.HTTPError" with HTTP status 401 or 403 from the upstream usage endpoint
Then both functions return "status" equal to "NEED_LOGIN" and "isLive" equal to False instead of "ACTIVE"

Scenario: [ERIF-HP-04] [Tier C - Integration] Pinned review_worktree isolates prechecks and execution from concurrent source commits, serializes same-target review and record-decision writers, and streams live_log_path
Given a temporary git repository with epic "demo_epic" whose precheck and fake reviewer CLI both verify "os.getcwd()" is inside ".worktrees/demo_epic-review-<pid>" pinned at candidate "<sha>", while a concurrent commit advances "HEAD" on the primary source checkout during prechecks/execution, a second concurrent same-target "run_external_review.py run" attempts to start, and "record-decision" waits on the same canonical target lock rather than overwriting in-flight rounds
When "run_external_review.py run --kind principal --epic-dir demo_epic --base HEAD^ --cli codex" executes against the primary source checkout
Then the primary review exits with code 0, collects prechecks and prompts strictly from "<sha>", records Round 1 bound to "<sha>" in "<source>/.devtool/epic/demo_epic/principal_review.md", writes live chunks during execution under "<source>/build/reviews/", rejects the concurrent same-target "run" with exit code 2 while serializing "record-decision" without clobbering "principal_review.md", and removes ".worktrees/demo_epic-review-<pid>" on completion

Scenario: [ERIF-HP-05] [Tier C - Integration] Principal review auto-derives pre-epic parent base commit when --base equals HEAD
Given a temporary git repository where commit C0 initializes "README.md" on "main" and commit C1 on "main" adds ".devtool/epic/demo_epic/" artefacts (HLD, "bdd_scenarios.md", and "task_01_sample.md") so "--base main" resolves equal to "HEAD" (C1)
When "run_external_review.py run --kind principal --epic-dir demo_epic --base main --cli claude" runs with a fake "claude" binary capturing its stdin prompt
Then the command exits with code 0, stderr contains "auto-derived pre-epic base" with C0's short SHA, and the captured prompt contains a non-empty epic diff against C0 rather than an empty diff

Scenario: [ERIF-HP-06] [Tier C - Integration] Standalone --doc and ad-hoc code reviews persist both .raw.log and full Phase A + Phase B triage .md under build/reviews/
Given a temporary git repository with two commits and a standalone RFC document "docs/rfc_sample.md" containing "# Sample RFC" and "## Overview"
When "run_external_review.py run --kind principal --doc docs/rfc_sample.md --base HEAD^ --cli codex" and "run_external_review.py run --base HEAD^ --cli codex" run with a fake "codex" binary emitting Phase A Red-Team fields and Phase B "[Minor] docs/rfc_sample.md:2 — tighten wording. Proposed: clarify" with "Verdict: PASS"
Then both commands exit with code 0, stream formatted triage output to stdout, create matching "*.raw.log" and "*.md" files under "<repo>/build/reviews/" containing "Position:", "Strongest-Objection:", and the Phase B findings table, and create zero "principal_review.md" or "review_results.md" files in "<repo>" or "<repo>/.devtool/epic/"

Scenario: [ERIF-HP-07] [Tier C - Integration] --developer-note threads across all 5 review entry points and agy prompts and --effort respect plan-mode and model suffixes
Given a temporary git repository with an epic "demo_epic", a passing "pr" receipt, and a standalone "docs/rfc.md", plus fake "codex", "agy", and local "ollama" server/CLI stubs capturing received prompts and argv
When "run_external_review.py run" executes across all 5 modes ("--kind principal --epic-dir", "--kind principal --doc", "--epic-dir", ad-hoc "--base HEAD^", and "--cli ollama") with "--developer-note 'Focus on lock ordering'", and "cli_command('agy', model, thinking)" is evaluated for "gemini-4-argon-high" ("high") vs "gemini-3.1-pro" ("high") vs "gemini-3.1-pro" ("none")
Then all 5 captured prompts contain "## Developer Special Instructions" followed by "Focus on lock ordering"
And both prompt templates preserve the exact heading "## Mandatory Dynamic Probing Rule" while instructing "agy --sandbox --mode plan" to use read-only static file tools instead of shell commands
And "agy" argv omits "--effort" for "gemini-4-argon-high" and when thinking is "none", and appends "--effort high" for non-suffixed "gemini-3.1-pro"
```

## 2. Edge Case and Boundary Scenarios (EC)

```gherkin
Scenario: [ERIF-EC-01] [Tier C - Integration] Partially staged GATE_LEDGER.md mutation or staged deletion in git index is rejected even when working tree appends valid rows
Given a temporary git repository with a committed ".devtool/GATE_LEDGER.md" containing a Gate 1 row
When (a) the Gate 1 row is edited or deleted and staged via "git add .devtool/GATE_LEDGER.md" with a valid Gate 2 row appended in the working tree, or (b) ".devtool/GATE_LEDGER.md" is deleted from the index via "git rm --cached .devtool/GATE_LEDGER.md" and recreated on disk with the original rows plus a valid Gate 2 row
Then "_bookkeeping_paths.is_append_only_gate_ledger_change(repo)" returns False in both cases (a) and (b)
And "verify_polyglot_registry._check_clean_working_tree(repo)" returns "status" equal to "FAIL" naming ".devtool/GATE_LEDGER.md" in both cases

Scenario: [ERIF-EC-02] [Tier C - Integration] Network URLError and HTTP 503 preserve offline quota cache fallback in fetch_claude_quota and fetch_codex_quota
Given a temporary HOME containing ".claude.json" cached utilization (five_hour 0.20, seven_day 0.15) with a logged-in OAuth fixture and a ".codex" SQLite rate-limit cache fixture
When "agy_quota.fetch_claude_quota()" and "agy_quota.fetch_codex_quota()" encounter "urllib.error.URLError('offline')" or "urllib.error.HTTPError" with HTTP status 503
Then neither function overrides cached logged-in utilization to "NEED_LOGIN", preserving offline fallback fractions with "isLive" equal to False

Scenario: [ERIF-EC-03] [Tier C - Integration] Invocation-attributed startup_idle_timeout kills silent streaming CLIs and frozen buffered claude/agy CLIs despite concurrent same-profile session activity while keeping active buffered CLIs alive
Given "--startup-idle-timeout 0.4" and "--idle-timeout 3.0" in "run_external_review.py" alongside background threads continuously touching both an unrelated "~/.claude/projects/other-project/unrelated.jsonl" file and a post-spawn unattributable same-profile "~/antigravity_homes/<prof>/.gemini/antigravity/brain/unrelated-conv/transcript.jsonl" file every 0.05s
When an eager-streaming "codex" stub sleeps 1.2s before emitting its first byte, an active buffered "claude" (and attributable "agy") stub emits 0 pipe bytes for 0.9s while updating its own "<encoded_exec_cwd>" (or "exec_cwd"-referencing "brain/<own_conv>/") transcript every 0.15s before printing "Verdict: PASS", and wedged buffered "claude" and "agy" stubs emit 0 pipe bytes with zero attributable transcript or "ps" delta for 1.2s
Then the silent "codex" attempt and both wedged "claude" and "agy" attempts are terminated within "< 1.3s" with "startup_stall_timeout" in "build/reviews/*_attempt*.raw.log" despite the concurrent unrelated Claude and same-profile AGY session activity
And the active buffered attempts survive past 0.4s without error (even when "ps" returns non-zero mid-poll) and complete with exit code 0

Scenario: [ERIF-EC-04] [Tier C - Integration] Scope-disclaiming empty-diff PASS prose is rejected as unparseable_verdict while concise Verdict: PASS succeeds
Given reviewer output A reading "The commit diff is empty. This verdict covers that empty delta only; it does not sign off the architecture.\nPosition: approve\nStrongest-Objection: none\nTop-3-Risks:\n1. none\nVerdict: PASS" and reviewer output B reading "Position: approve\nStrongest-Objection: none\nTop-3-Risks:\n1. none\nVerdict: PASS\n"
When "classify_review_attempt()" evaluates output A and output B with exit code 0 and zero tree changes
Then output A returns "cls.kind" equal to "unparseable_verdict" with reason containing "scope-disclaiming PASS" (causing single-CLI "run_external_review.py" to exit with code 2 without recording a round)
And output B returns "cls.kind" equal to "verdict" and "cls.verdict" equal to "PASS"

Scenario: [ERIF-EC-05] [Tier C - Integration] rounds_in, critic_review, lifecycle_runner, and check_tasks ignore fenced ## Round headings in archives and preserve findings below embedded ## Summary or ## Findings headings
Given a "review_results.md" file containing "## Superseded Rounds" with "### Revision 1 — Round 1" whose fenced raw output block contains a literal "## Round 1" line, followed by active "## Round 1" whose body contains unfenced "## Summary" and "## Findings" subheadings above "| 1 | Important | `scripts/foo.py:12` | Bug | open |"
When "run_external_review.rounds_in()", "critic_review._parse_review_rounds()", "lifecycle_runner._recorded_review_rounds()", and "check_tasks._parse_review_rounds_summary()" parse "review_results.md"
Then all four consumers report exactly 1 active round (`Round 1`), retain the full `Important` finding row below "## Findings", and ignore the fenced "## Round 1" line inside "## Superseded Rounds"

Scenario: [ERIF-EC-06] [Tier C - Integration] FINDING_UNBRACKETED parses unbracketed Severity path:locator em-dash lines without matching generic prose bullets
Given reviewer output containing "Important task_04.md:Requirement Analysis §1 — Stale reference to task_03. Proposed: update link" and "- Critical scripts/foo.py:42 – Missing lock release. Proposed: wrap in finally" alongside prose "- Important context: this is good documentation"
When "run_external_review.parse_findings()" parses the defect output under "CHANGES REQUIRED" and the prose-only output under "PASS", and "delta_round_context()" renders Round 2 delta instructions
Then "parse_findings()" extracts both unbracketed findings `("Important", "task_04.md:Requirement Analysis §1", ...)` and `("Critical", "scripts/foo.py:42", ...)` on the defect output, returns `[]` on the prose-only output, and "delta_round_context()" ends with the explicit finding-syntax and "Verdict: PASS | CHANGES REQUIRED" reminder
```

## 3. State Transition Scenarios (ST)

```gherkin
Scenario: [ERIF-ST-01] [Tier C - Integration] Rogue tree_modified candidate (including staged edits and commits) rotates cleanly under --auto-quota and fails closed exit 2 in single-CLI mode while keeping source_wt clean
Given a temporary git repository with epic "demo_epic" where fake provider "claude" creates untracked directory ":memory:/" and "DEMO-created.txt" and stages an index edit via "git add" inside its working directory before printing "Verdict: PASS", while fake provider "codex" asserts a byte-clean working tree and index at the candidate SHA before printing "Verdict: PASS"
When "run_external_review.py run --kind principal --epic-dir demo_epic --base HEAD^ --cli claude" runs first, followed by "run_external_review.py run --kind principal --epic-dir demo_epic --base HEAD^ --auto-quota --provider-priority claude,codex" with live quota mocked above thresholds
Then the single-CLI run exits with code 2, prints "reviewer modified working tree", logs "DEMO-created.txt" in "build/reviews/*_attempt1_*.raw.log", and leaves "<repo>/DEMO-created.txt" and "<repo>/:memory:" absent on the source checkout
And the "--auto-quota" run resets HEAD, index, and untracked files in the detached worktree after "claude", rotates to "codex", exits with code 0, and records "claude/default: SKIPPED (tree modified:" alongside "- **CLI**: codex" in "principal_review.md"

Scenario: [ERIF-ST-02] [Tier C - Integration] Runtime OAuth refresh failure and structured AGY_ERROR banners rotate under --auto-quota while 12-line 429 prose essay stays bad_review exit 2
Given "--auto-quota --provider-priority claude,agy,codex" where "claude" exits 1 with "Error: Failed to authenticate: OAuth session expired and could not be refreshed", "agy" profile "p1" exits 0 emitting "AGY_ERROR: Rate limit / quota exhausted for model" with no Verdict, and "codex" emits a clean "Verdict: PASS"
When "run_external_review.py run --kind principal --epic-dir demo_epic --base HEAD^ --auto-quota --provider-priority claude,agy,codex" runs, and separately "--cli codex" emits a 12-line architectural essay mentioning "HTTP 429 RESOURCE_EXHAUSTED" with exit 1 and no structured error banner or Verdict
Then the "--auto-quota" run rotates past "claude" ("auth_failure") and "agy/p1" ("quota_failure") to "codex" and exits with code 0
And the 12-line prose essay run classifies as "bad_review" and fails closed with exit code 2

Scenario: [ERIF-ST-03] [Tier C - Integration] --new-revision archives committed rounds monotonically with K = max(existing_revs) + 1 using post-archival source history and resets downstream parsers to active Round 1
Given an epic "demo_epic" whose "principal_review.md" already has 2 completed rounds ("## Round 1" and "## Round 2") committed in HEAD ("MAX_REVIEW_ROUNDS = 2")
When "run_external_review.py run --kind principal --epic-dir demo_epic --base HEAD^ --cli codex --new-revision" runs to record a new full-scope Round 1 (even though the pinned HEAD worktree still contains the pre-archival committed 2 rounds!) and Round 2, and "--new-revision" runs a second time to start Revision 3's Round 1 while both "lifecycle_runner" principal writers ("_apply_minor_fixes" and "_apply_aligned_fixes") and code writer ("_record_review_decisions") serialize on the canonical target lock concurrently with review recording and archival
Then the first "--new-revision" moves the original 2 rounds under top-of-file "## Superseded Rounds" as "### Revision 1 — Round 1" and "### Revision 1 — Round 2" above active "## Round 1" (sending a full-scope Round 1 prompt rather than a delta from the superseded rounds)
And the second "--new-revision" archives the second pair as "### Revision 2 — Round 1" and "### Revision 2 — Round 2" (never jumping to "Revision 3")
And "rounds_in()", "critic_review._parse_review_rounds()", "lifecycle_runner._recorded_review_rounds()", and "check_tasks._parse_review_rounds_summary()" all report strictly the active revision's Round 1

Scenario: [ERIF-ST-04] [Tier C - Integration] collect_facts constructs effective_env with kit_env, discloses redacted DB/port vars, and honors kit_env-populated task Needs
Given a temporary git repository with an epic HLD declaring "Integration results: python3 -c \"import os, pathlib; pathlib.Path('build/out.xml').write_text(os.environ['D3NEXUS_KIT'])\" -> build/out.xml", a task file declaring non-C2 "Needs" variable "D3NEXUS_KIT" plus a "# tier: C2" row needing "SIMULATOR_UDID", and caller environment exporting "DATABASE_URL=postgres://user:secret@localhost:5432/app" and "PORT=5432" with "D3NEXUS_KIT" unset in raw "os.environ"
When "run_external_review.collect_facts()" executes on the repository
Then "collect_facts()" populates "D3NEXUS_KIT" via "effective_env" ("kit_env"), does not require C2-only "SIMULATOR_UDID", runs the integration command to exit 0, and prints "info: [Pre-check env] effective:" to stderr with "DATABASE_URL=<set>" (never leaking "secret") and "PORT=5432"
```

## 4. Architecture and Isolation Scenarios (AR)

```gherkin
Scenario: [ERIF-AR-01] [Tier C - Integration] persona_config._MODEL_FAILURE_PATTERNS detects OAuth session expiry while preserving Sub-Epic C1b build_dispatch_argv boundary
Given "scripts/persona_config.py" in the repository
When "persona_config.classify_model_failure_output()" (or "_MODEL_FAILURE_PATTERNS" matching) evaluates "Error: Failed to authenticate: OAuth session expired and could not be refreshed" and "OAuth token expired"
Then the matcher identifies both strings as model/auth availability failures
And "persona_config.build_dispatch_argv" signature and "--effort" behavior remain unchanged for Sub-Epic C1b

Scenario: [ERIF-AR-02] [Tier C - Integration] SIGTERM/SIGHUP signal guard, pre-allocated owner_id lease try/finally, and _terminate_process_group reap SIG_IGN grandchildren, release agy pool leases across mid-acquire, pre-spawn, and spawn windows, and delete review_worktree
Given a live "run_external_review.py" subprocess acquiring an "agy" profile lease in an isolated "agy_profile_leases.json" inside ".worktrees/demo_epic-review-<pid>" (tested across three interruption points: inside "acquire()" immediately after persisting the lease before returning `Acquisition`, during post-acquire prompt construction before "_execute_candidate()", and while a spawned fake "agy" child has a grandchild process ignoring "SIGTERM" via "signal.SIG_IGN")
When "SIGTERM" (or "SIGHUP") is sent to the "run_external_review.py" subprocess, and separately "_terminate_process_group()" runs on a timed-out wrapper process that exits immediately on "SIGTERM" while its "SIG_IGN" grandchild stays in the same "pgid"
Then the signaled "run_external_review.py" process exits with code "128 + signum", leaves zero active leases in "agy_profile_leases.json" across all three interruption windows, removes ".worktrees/demo_epic-review-<pid>", and reaps the "SIG_IGN" grandchild via "os.killpg(pgid, signal.SIGKILL)" so zero processes in "pgid" survive

Scenario: [ERIF-AR-03] [Tier C - Integration] --new-revision on a fresh epic without existing rounds is an idempotent no-op
Given an epic "demo_epic" with no existing "principal_review.md" file (or a header-only file with zero "## Round N" sections)
When "run_external_review.py run --kind principal --epic-dir demo_epic --base HEAD^ --cli codex --new-revision" executes
Then the command exits with code 0 and writes "## Round 1" cleanly without emitting an empty "## Superseded Rounds" section

Scenario: [ERIF-AR-04] [Tier C - Integration] scripts/verify.sh Section 53 registers all 5 ERIF suites and review/implementation SKILL.md docs stay under word caps and pass check_document.py
Given the repository's "scripts/verify.sh", "skills/principal-review/SKILL.md", "skills/cross-model-review/SKILL.md", "skills/dev-implementation/SKILL.md", and both review prompt templates
When Section "53" entries in "scripts/verify.sh" and markdown quality / word-count invariants are inspected and "bash scripts/verify.sh --static-only --quiet" executes
Then Section "53" registers all five "tests/test_erif_*_integration.py" suites with "tests/test_erif_e2e_acceptance_integration.py" marked smoke-eligible ("True")
And "skills/dev-implementation/SKILL.md" remains <= 4500 words, all modified markdown files pass "check_document.py" with 0 findings, and "verify.sh --static-only --quiet" exits with code 0
```

## 5. Fault Resilience and Error-Handling Scenarios (FR)

```gherkin
Scenario: [ERIF-FR-01] [Tier C - Integration] review_worktree fails closed with ProofBlocked on disk budget breach without leaving partial worktree directories
Given a temporary git repository where "_worktree_storage.check_disk_budget" reports "status" equal to "BLOCK"
When "proof_workspace.review_worktree(repo, 'low_disk_epic')" is entered (and when "run_external_review.py" encounters "ProofBlocked('disk budget')")
Then "review_worktree" raises "ProofBlocked('disk budget')" without creating any "<repo>/.worktrees/low_disk_epic-review-*" directory, and "run_external_review.py" exits with code 2 printing a clear disk-budget error to stderr

Scenario: [ERIF-FR-02] [Tier C - Integration] fetch_claude_quota sets clear Vietnamese OAuth expiry countdown on HTTP 401 without raising uncaught exceptions
Given a mocked "urllib.request.urlopen" raising "urllib.error.HTTPError(..., 401, 'Unauthorized', ...)" inside "agy_quota.fetch_claude_quota()"
When "agy_quota.fetch_claude_quota()" returns its quota dictionary
Then the returned dict has "status" equal to "NEED_LOGIN", "isLive" equal to False, and "remainingCountdown" equal to "Phiên OAuth hết hạn (401/403)"

Scenario: [ERIF-FR-03] [Tier C - Integration] Dirty tree lists every blocking file on exit 2 and zero-candidate preflight exits 3 with quota reset times without mutating leases or running prechecks
Given a temporary git repository with epic "demo_epic", an HLD "Integration results:" command that writes a marker file "build/precheck_ran.marker" if executed, an isolated "agy_profile_leases.json", and mocked provider quotas where "claude" is "NEED_LOGIN" and "codex" has "5H = 4%" ("resets=15:00 (2h 10m)")
When "run_external_review.py" runs first with dirty tracked/untracked files "README.md" and "notes.tmp", and second on a clean tree with "--auto-quota --provider-priority claude,codex"
Then the dirty-tree run exits with code 2 and stderr contains "commit or stash your changes before a review:" followed by both "README.md" and "notes.tmp"
And the clean-tree exhausted run exits with code 3 without creating "build/precheck_ran.marker" or mutating "agy_profile_leases.json" or "principal_review.md", prints "resets=15:00 (2h 10m)" on the "codex/default: SKIPPED (quota:" line, and omits the word "quota" from the "claude/default: SKIPPED (account status=NEED_LOGIN)" line

Scenario: [ERIF-FR-04] [Tier C - Integration] collect_facts raises two-arg PreconditionFailedError before spawning pytest when a required non-C2 task Verification Needs variable is unset in effective_env
Given a temporary git repository with an epic HLD declaring "Integration results: python3 -c \"open('build/ran.marker', 'w').write('1')\" -> build/out.xml" and ".devtool/epic/demo_epic/task_01_db.md" containing a non-C2 "TIER-C" row with "Needs" equal to "TEST_DATABASE_URL" while "TEST_DATABASE_URL" is absent from both "os.environ" and "kit_env"
When "run_external_review.collect_facts()" (or "run_external_review.py run --epic-dir demo_epic") executes
Then "PreconditionFailedError" is raised with `gate == "Task Verification Needs"` and `reason` naming "TEST_DATABASE_URL" (CLI exit code 2), and "build/ran.marker" is never created on disk
```
