# Gate 4 Throughput — Adversarial BDD Scenarios

- **Epic**: `gate4_throughput`
- **Prefix**: `G4T`
- **Dimensions**: Happy Path (`HP`), Edge Cases (`EC`), State Transitions (`ST`), Architecture and Isolation (`AR`), Fault Resilience (`FR`)
- **Host**: every scenario runs as hermetic Tier C1 inside pytest `tmp_path`; no scenario writes to the real `.devtool/` of this checkout, to its git common directory, or to a consumer repository.
- **Fixture vocabulary**: a "fixture repository" is a temporary git repository with one commit, `.agents/quality/check_quality.json` and one provider manifest whose capabilities are one-line `python3 -c` commands that write a marker file under `build/markers/` and exit with a chosen code. "Runs the runner" means `python3 skills/quality_check/resources/scripts/verify_polyglot_registry.py .agents/quality/check_quality.json --profile <profile> --execute` with the fixture repository as working directory. A "kit stand-in" is a temporary git repository to which `_state_envelope.KIT_ROOT` is patched. Every fixture manifest passes its own stack validator: a `coverage` capability is written as `{"command": [...], "threshold": 0.0}`; Python, Android and iOS manifests define an `architecture` capability even when the profile under test does not list it; web manifests define `type_check`, `lint`, `test_unit` and `test_e2e`.

## Table of Contents

- [Dimension 1 Happy Path Scenarios](#dimension-1-happy-path-scenarios)
- [Dimension 2 Edge Cases and Boundary Conditions](#dimension-2-edge-cases-and-boundary-conditions)
- [Dimension 3 State Transitions and Idempotency](#dimension-3-state-transitions-and-idempotency)
- [Dimension 4 Architecture Isolation and Zero-Bloat Boundaries](#dimension-4-architecture-isolation-and-zero-bloat-boundaries)
- [Dimension 5 Fault Resilience and Fail-Closed Guards](#dimension-5-fault-resilience-and-fail-closed-guards)

## Dimension 1 Happy Path Scenarios

```gherkin
Scenario: [G4T-HP-01] [Tier C - Integration] A new untagged finding in a previously fixed file stays auto-fixable
Given review rounds where round 1 has an Important finding at "scripts/a.py:10" decided "fixed in abc1234" and round 2 has an Important finding at "scripts/a.py:200" whose Problem cell contains neither "[INCOMPLETE_FIX]" nor "[NEW_REGRESSION]"
When auto_triage_section(2, rounds, latest_round_2_rows) runs
Then the joined output contains "AUTO_FIX_ELIGIBLE" and does not contain "FIX_LOOP"

Scenario: [G4T-HP-02] [Tier C - Integration] State writes that target the kit's own checkout are dropped while a test harness is active
Given a kit stand-in whose ".devtool/state/quality_active.json" and ".devtool/logs/events_demo.jsonl" already exist with known bytes, and the environment variable PYTEST_CURRENT_TEST set
When update_quality_run(stand_in, "run-1", epic_slug="demo", profile="epic", status="passed") and update_epic_heartbeat(stand_in, "demo", stage="Stage 3", sub_step="quality_check") run
Then neither call raises
And both files are byte-identical to their state before the calls and no other file exists under ".devtool/" that was absent before

Scenario: [G4T-HP-03] [Tier C - Integration] State writes for any other repository are unaffected by the harness guard
Given a kit stand-in, a second temporary git repository "consumer" that is not the stand-in, and the environment variable PYTEST_CURRENT_TEST set
When update_quality_run(consumer, "run-1", epic_slug="demo", profile="epic", status="passed") and update_epic_heartbeat(consumer, "demo", stage="Stage 3") run
Then "consumer/.devtool/state/quality_active.json" has a "runs" entry "run-1" with status "passed"
And "consumer/.devtool/logs/events_demo.jsonl" has at least 1 line

Scenario: [G4T-HP-04] [Tier C - Integration] verify.sh --static-only runs the static sections and no suite
Given the repository root of this checkout
When "bash scripts/verify.sh --static-only" runs
Then the exit code is 0 and stdout contains "== 10." and "PASS — safe to publish"
And stdout contains neither "11–16" nor "test suites"

Scenario: [G4T-HP-05] [Tier C - Integration] verify.sh --suites-only runs the registered suites and no static section
Given a temporary git repository holding a copy of "scripts/verify.sh" and a passing unittest file at "scripts/test_lifecycle_signals.py", and no plugin manifest at all
When "bash scripts/verify.sh --suites-only --full" runs there
Then the exit code is 0 and stdout contains "Ran 1 test suites" and "PASS — safe to publish"
And stdout does not contain "== 1."

Scenario: [G4T-HP-06] [Tier C - Integration] A failed static capability stops the provider before its first heavy capability
Given a fixture repository whose Python provider manifest declares "heavy_capabilities" ["test", "coverage"] and an "epic" profile ["format", "lint", "test", "coverage", "contracts"], where "format" exits 1 and every other capability exits 0
When the runner runs with profile "epic"
Then the exit code is 1 and marker files exist for "format" and "lint" only
And the provider result has status "FAIL", checks "test", "coverage" and "contracts" have status "BLOCKED", and "blockers" holds one entry per skipped capability with code "skipped_after_failure" whose message names "format"

Scenario: [G4T-HP-07] [Tier C - Integration] The web provider applies the same fail-fast rule in its own capability loop
Given a fixture repository whose web provider manifest has an "epic" profile ["type_check", "lint", "test_unit", "test_e2e"], where "type_check" exits 1 and the others exit 0
When the runner runs with profile "epic"
Then marker files exist for "type_check" and "lint" only
And the web provider result has status "FAIL" and its "test_unit" and "test_e2e" checks have status "BLOCKED", each with a blocker whose code is "skipped_after_failure" and whose message names "type_check"

Scenario: [G4T-HP-08] [Tier C - Integration] Web capabilities are planned and reported as individual steps
Given a fixture repository on branch "epic/demo" with a single web provider "web-quality" whose "pr" profile is ["type_check", "lint", "test_unit"], all exiting 0
When the runner runs with profile "pr"
Then ".devtool/logs/events_demo.jsonl" contains completion messages naming "(web-quality:type_check)", "(web-quality:lint)" and "(web-quality:test_unit)" and none naming "(web-quality:web)"
And every quality-check message of that run carries the counter total 3 in the form "[<i>/3]"

Scenario: [G4T-HP-09] [Tier C - Integration] A capability with an unchanged closure is served from the cache
Given a fixture repository with a clean work tree whose "coverage" capability appends one line to "build/markers/coverage" and writes "build/cov.xml", and whose provider manifest declares "capability_cache": {"coverage": {"closure": ["src"], "artifacts": ["build/cov.xml"]}}
When the runner runs with profile "epic" twice and "build/cov.xml" is deleted between the runs
Then "build/markers/coverage" has exactly 1 line after the second run
And the second provider result's "coverage" check has status "PASS" and a summary starting with "cache_hit" that contains the full HEAD SHA
And "build/cov.xml" exists again with its original content

Scenario: [G4T-HP-10] [Tier C - Integration] Worktrees of one repository share the cache
Given the fixture repository of G4T-HP-09 after one "epic" run in the main checkout, and a linked worktree created with "git worktree add" at the same commit
When the runner runs with profile "epic" inside the linked worktree
Then the "coverage" command does not execute there, the check summary starts with "cache_hit", and "build/cov.xml" is restored inside the linked worktree
And exactly one record file named "<provider>__coverage.json" exists under "<git common dir>/d3nexus/quality-cache/"

Scenario: [G4T-HP-11] [Tier C - Integration] The lifecycle runner runs profile pr before review and profile epic once after convergence
Given a LifecycleRunner whose implementation stage is complete, a recording dispatcher that returns a passing gate4-verifier report for every brief, and a cross-model review that passes on round 1 after one metadata commit
When run() advances from the implementation stage to completion of Stage 3
Then the recorded gate4-verifier briefs are exactly two, the first containing "--profile pr --execute" and the second containing "--profile epic --execute"
And the review call is recorded between the two briefs and the final stage is "awaiting_finish"

Scenario: [G4T-HP-12] [Tier C - Integration] The kit manifest runs every suite once per Gate 4
Given ".agents/quality/python-quality.json" of this checkout and "scripts/verify.sh"
When the "epic" profile capability list and commands are read
Then "test" is ["bash", "scripts/verify.sh", "--suites-only", "--full", "--quiet"] and "architecture" is ["bash", "scripts/verify.sh", "--static-only", "--quiet"]
And no other capability of any profile contains the argument "pytest", "unittest" or "scripts/verify.sh"
```

## Dimension 2 Edge Cases and Boundary Conditions

```gherkin
Scenario: [G4T-EC-01] [Tier C - Integration] A tagged repeat on a previously fixed path halts with FIX_LOOP
Given review rounds where round 1 has an Important finding at "scripts/a.py:10" decided "fixed in abc1234" and round 2 has an Important finding at "scripts/a.py:12" whose Problem cell starts with "[INCOMPLETE_FIX]"
When auto_triage_section(2, rounds, latest_round_2_rows) runs
Then the joined output contains "CIRCUIT_BREAKER_HALT (FIX_LOOP)" and "scripts/a.py"
And it contains a line starting with "- **Fix-loop findings**:" that lists the round 2 finding number

Scenario: [G4T-EC-02] [Tier C - Integration] A repeat tag on a path that was not fixed in the previous round is not a fix loop
Given review rounds where round 1 has an Important finding at "scripts/a.py:10" decided "fixed in abc1234" and round 2 has an Important finding at "scripts/b.py:5" whose Problem cell contains "[NEW_REGRESSION]"
When auto_triage_section(2, rounds, latest_round_2_rows) runs
Then the joined output contains "AUTO_FIX_ELIGIBLE" and does not contain "FIX_LOOP"

Scenario: [G4T-EC-03] [Tier C - Integration] The harness guard keys on both harness variables and is off without them
Given a kit stand-in with no ".devtool/" directory
When update_quality_run(stand_in, "run-a", status="passed") runs with VERIFY_SH_ACTIVE "1" and PYTEST_CURRENT_TEST unset, and then update_quality_run(stand_in, "run-b", status="passed") runs with both variables unset
Then after the first call "stand_in/.devtool" does not exist
And after the second call "stand_in/.devtool/state/quality_active.json" has a "runs" entry "run-b" and no entry "run-a"

Scenario: [G4T-EC-04] [Tier C - Integration] verify.sh rejects the two scope flags together
Given the repository root of this checkout
When "bash scripts/verify.sh --static-only --suites-only" runs
Then the exit code is 2, stderr contains "mutually exclusive", and stdout contains no line starting with "=="

Scenario: [G4T-EC-05] [Tier C - Integration] Every test file under tests is registered in verify.sh exactly once
Given the output of "git ls-files 'tests/test_*.py'" and the text of "scripts/verify.sh"
When each listed path is counted as a quoted suite path in the SUITES table
Then every path occurs exactly once

Scenario: [G4T-EC-06] [Tier C - Integration] A failed heavy capability skips every later capability of the provider
Given a fixture repository whose Python provider declares "heavy_capabilities" ["test", "coverage"] and an "epic" profile ["format", "test", "coverage", "contracts"], where "test" exits 1 and the others exit 0
When the runner runs with profile "epic"
Then marker files exist for "format" and "test" only
And checks "coverage" and "contracts" have status "BLOCKED" with code "skipped_after_failure" naming "test"

Scenario: [G4T-EC-07] [Tier C - Integration] A failure after the last heavy capability skips nothing
Given a fixture repository whose Python provider declares "heavy_capabilities" ["test"] and an "epic" profile ["format", "test", "contracts", "docs"], where "contracts" exits 1 and the others exit 0
When the runner runs with profile "epic"
Then marker files exist for all four capabilities, no check has status "BLOCKED", and the provider status is "FAIL"

Scenario: [G4T-EC-08] [Tier C - Integration] A committed change inside the closure is a cache miss
Given the fixture repository of G4T-HP-09 after one "epic" run
When a file under "src" is changed and committed and the runner runs with profile "epic" again
Then "build/markers/coverage" has exactly 2 lines, the "coverage" check summary does not start with "cache_hit", and the stored record's "head_sha" equals the new HEAD

Scenario: [G4T-EC-09] [Tier C - Integration] A change to the command or to a key command output is a cache miss
Given the fixture repository of G4T-HP-09 after one "epic" run, with the "coverage" entry of "capability_cache" also declaring "key_commands" [["python3", "-c", "print(open('toolchain.txt').read())"]] over an untracked ignored file "toolchain.txt" containing "1"
When (a) the capability command gains one extra argument and is committed outside the closure, and separately (b) "toolchain.txt" changes to "2"
Then in both cases the next "epic" run executes the command and the check summary does not start with "cache_hit"

Scenario: [G4T-EC-10] [Tier C - Integration] Capabilities without a cache entry always run live and malformed entries are rejected
Given a fixture repository with "test" and "coverage" capabilities whose provider manifest has no "capability_cache" key
When the runner runs with profile "epic" twice
Then both commands execute twice and no record exists under "<git common dir>/d3nexus/quality-cache/"
And validating a manifest whose "capability_cache" is {"coverage": {"closure": "src"}}, {"coverage": {"closure": ["/abs"]}}, {"coverage": {"closure": ["../x"]}}, {"coverage": {"closure": ["src"], "artifacts": ["../out"]}} or {"ghost": {"closure": ["src"]}} (where "ghost" is not a declared capability) with each of the Python, Rust, Flutter, Android, iOS and web validators returns a finding with code "invalid_capability_cache" for each

Scenario: [G4T-EC-11] [Tier C - Integration] Only an epic receipt can be marked complete
Given a temporary git repository with a clean work tree and "build/quality/gate4_receipt.json" equal to {"status": "PASS", "profile": "pr", "repository_sha": <HEAD>}
When mark_gate4_complete_on_receipt(repo_root) runs
Then it returns {"status": "FAIL", "gate4_complete": false, "reason": "receipt_profile_not_epic"} and the receipt file is byte-identical

Scenario: [G4T-EC-12] [Tier C - Integration] The consumer rollout reference names each repository's measured bottleneck
Given "skills/quality_check/references/gate4-speed-guide.md" of this checkout
When its text is read
Then it contains the headings "D3Nexus", "lyrics-sync", "nexus", "android_digital_wallet" and "ios_digital_wallet", the words "closure", "key_commands" and "heavy_capabilities", and a sentence warning that repository-local manifest key whitelists must accept "capability_cache"
And "skills/quality_check/SKILL.md" links to that file

Scenario: [G4T-EC-13] [Tier C - Integration] Android- and iOS-shaped manifests follow the same fail-fast rule through the generic loop
Given (a) a fixture repository whose provider skill is "d3nexus:android-quality-check" with an "epic" profile ["license", "format", "lint", "bcv", "architecture", "test", "coverage"] and no "heavy_capabilities", where "lint" exits 1, and (b) a fixture repository whose provider skill is "d3nexus:ios-quality-check" with "heavy_capabilities" ["architecture", "test", "coverage"] and an "epic" profile ["format", "lint", "architecture", "boundaries", "test", "coverage"], where "format" exits 1; every other capability exits 0
When the runner runs with profile "epic" in each repository
Then in (a) marker files exist for "license", "format", "lint", "bcv" and "architecture" only, and "test" and "coverage" have status "BLOCKED" with code "skipped_after_failure" naming "lint"
And in (b) marker files exist for "format" and "lint" only, and "architecture", "boundaries", "test" and "coverage" have status "BLOCKED" with code "skipped_after_failure" naming "format"
```

## Dimension 3 State Transitions and Idempotency

```gherkin
Scenario: [G4T-ST-01] [Tier C - Integration] Existing breaker precedence is unchanged
Given (a) round 2 rows holding one Important finding under "shared-contracts/api_contract.md" and one tagged "[INCOMPLETE_FIX]" finding on a path fixed in round 1, and (b) round 3 rows holding one Critical finding on a path never fixed before
When auto_triage_section runs for (a) with number 2 and for (b) with number 3 and max_rounds 3
Then (a) contains "CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)" and not "(FIX_LOOP)"
And (b) contains "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL_REMAINING)"

Scenario: [G4T-ST-02] [Tier C - Integration] Finished quality runs older than the retention window are pruned on write
Given a temporary git repository whose "quality_active.json" holds run "old" with status "passed" finished 15 days ago, run "recent" with status "failed" finished 13 days ago, and run "live" with status "running", the pid of the current process and an "updated_at" of now
When run_state_transaction(repo, "quality_active.json", <mutator that adds run "new" with status "passed">) runs, as the quality runner does
Then the "runs" keys are exactly "recent", "live" and "new"
And a second transaction whose mutator re-adds run "old" with a "finished_at" of 15 days ago keeps "old", because a run written by the current transaction is never pruned

Scenario: [G4T-ST-03] [Tier C - Integration] The kit manifest keeps its profiles and heavy capability list
Given ".agents/quality/python-quality.json" of this checkout
When it is parsed
Then "heavy_capabilities" equals ["test", "architecture"]
And profiles "pr", "epic", "release" and "scheduled" list the same capability names in the same order as before this epic

Scenario: [G4T-ST-04] [Tier C - Integration] Profiles scheduled and release run every capability despite failures
Given the fixture repository of G4T-HP-06 with identical "release" and "scheduled" profiles
When the runner runs with profile "release" and then with profile "scheduled"
Then after each run marker files exist for all five capabilities and no check has status "BLOCKED"

Scenario: [G4T-ST-05] [Tier C - Integration] Profile release never reads the cache and refreshes the record
Given the fixture repository of G4T-HP-09 after one "epic" run, with a "release" profile listing "coverage"
When the runner runs with profile "release"
Then "build/markers/coverage" has exactly 2 lines and the check summary does not start with "cache_hit"
And the record's "recorded_at" is later than before the run

Scenario: [G4T-ST-06] [Tier C - Integration] Code review starts only on a SHA with a passing quality receipt
Given a temporary git repository with an epic directory "demo", a clean work tree, and a fake "claude" executable first on PATH that writes a marker file when invoked
When "run_external_review.py run" runs in code mode for epic "demo" with the claude CLI (a) with no receipt, (b) with a PASS "pr" receipt bound to another SHA, and (c) with a PASS "pr" receipt bound to HEAD
Then (a) and (b) exit 2 with stderr containing "quality receipt" and the marker file is absent
And (c) invokes the fake reviewer
And with one completed code round already recorded for "demo" and a new Fix commit at HEAD that has no receipt, the next run invokes the fake reviewer, because the receipt is required at round 1 entry only

Scenario: [G4T-ST-07] [Tier C - Integration] The Pre-Review Gate is a state update and Gate 4 is recorded once
Given the LifecycleRunner setup of G4T-HP-11 with sync_gate_ledger recorded
When run() advances from the implementation stage to completion of Stage 3
Then sync_gate_ledger is called for gate 4 exactly once, after the brief containing "--profile epic --execute"
And a state whose "last_verdict" starts with "Pre-Review Gate PASS (" is saved before the review call

Scenario: [G4T-ST-08] [Tier C - Integration] A passing pr run writes a pr receipt and never replaces or removes an epic receipt
Given a fixture repository with a clean work tree whose "pr" and "epic" profiles pass
When the runner runs with profile "pr"
Then "build/quality/gate4_receipt.json" has status "PASS", profile "pr", "repository_sha" equal to HEAD and "gate4_complete" false
And after a passing "epic" run on the same SHA, a further passing "pr" run leaves the receipt with profile "epic"
And with a capability changed to exit 1, a "pr" run leaves an existing "epic" receipt byte-identical and removes an existing "pr" receipt
```

## Dimension 4 Architecture Isolation and Zero-Bloat Boundaries

```gherkin
Scenario: [G4T-AR-01] [Tier C - Integration] Repeat tags are matched literally and only in the Problem cell
Given review rounds where round 1 fixed "scripts/a.py" and round 2 has Important findings on "scripts/a.py" whose Problem cells are "incomplete fix of the guard", "[incomplete_fix] lower case" and "see [INCOMPLETE_FIX] in Location" with the tag present only in the Location cell of the third
When auto_triage_section(2, rounds, latest_round_2_rows) runs
Then the joined output contains "AUTO_FIX_ELIGIBLE" and does not contain "FIX_LOOP"

Scenario: [G4T-AR-02] [Tier C - Integration] --no-fail-fast restores run-everything behaviour for profile epic
Given the fixture repository of G4T-HP-06
When the runner runs with profile "epic" and "--no-fail-fast"
Then marker files exist for all five capabilities and no check has status "BLOCKED"

Scenario: [G4T-AR-03] [Tier C - Integration] A dirty closure bypasses the cache in both directions
Given the fixture repository of G4T-HP-09 after one "epic" run
When a tracked file under "src" is edited without committing and the runner runs with profile "epic"
Then the command executes and the check summary does not start with "cache_hit" and contains "cache_skipped: dirty_closure"
And the stored record is byte-identical to before the run

Scenario: [G4T-AR-04] [Tier C - Integration] Only a passing live run is stored
Given a fixture repository whose "coverage" capability has a "capability_cache" entry and exits 1
When the runner runs with profile "epic" twice
Then the command executes twice and no record for "coverage" exists

Scenario: [G4T-AR-05] [Tier C - Integration] The cache engine never reads or writes outside the repository and its git common directory
Given a fixture repository and a cache entry {"closure": ["src"], "artifacts": ["../escape.txt"]} that bypassed manifest validation
When _capability_cache.lookup and _capability_cache.store are called directly with that entry
Then both return without touching "../escape.txt" and store returns a result whose "stored" is false with reason "unsafe_artifact_path"

Scenario: [G4T-AR-06] [Tier C - Integration] --no-receipt-check keeps standalone reviews possible
Given the repository of G4T-ST-06 with no receipt
When "run_external_review.py run" runs in code mode for epic "demo" with the claude CLI and "--no-receipt-check"
Then the fake reviewer is invoked

Scenario: [G4T-AR-07] [Tier C - Integration] Skills and rules state the new order within their size caps
Given "skills/dev-lifecycle/SKILL.md", "skills/dev-implementation/SKILL.md", "skills/cross-model-review/SKILL.md" and "rules/CRITICAL_RULES.md" of this checkout
When their text is read
Then each contains "Pre-Review Gate" and none contains "Gate 4 Local PASS"
And the three skill files contain "--profile pr", "rules/CRITICAL_RULES.md" is at most 8192 bytes and 1000 words, "skills/dev-lifecycle/SKILL.md" is at most 2500 words, and "skills/dev-implementation/SKILL.md" is at most 4500 words

Scenario: [G4T-AR-08] [Tier C - Integration] Documentation and templates describe fail-fast and the cache block
Given "skills/quality_check/SKILL.md", "skills/setup_quality_check/SKILL.md" and "RELEASE_NOTES.md" of this checkout
When their text is read
Then "skills/quality_check/SKILL.md" contains "skipped_after_failure", "--no-fail-fast" and "capability_cache"
And "skills/setup_quality_check/SKILL.md" contains "capability_cache" and "closure", and "RELEASE_NOTES.md" contains "key whitelist"
And "docs/lifecycles.en.md" contains "Pre-Review Gate" and "EXEC --> PRG" and does not contain "EXEC --> G4", and "skills/dev-lifecycle/references/autonomous-mode.md" contains "Pre-Review Gate"
```

## Dimension 5 Fault Resilience and Fail-Closed Guards

```gherkin
Scenario: [G4T-FR-01] [Tier C - Integration] The harness guard covers a linked worktree of the kit
Given a kit stand-in with a linked worktree "wt" created by "git worktree add", "_state_envelope.KIT_ROOT" patched to "wt", and PYTEST_CURRENT_TEST set
When update_quality_run(wt, "run-1", status="passed") and update_epic_heartbeat(wt, "demo", stage="Stage 3") run
Then neither "stand_in/.devtool" nor "wt/.devtool" exists afterwards
And a second linked worktree "sibling" of the stand-in that already holds ".devtool/state/quality_active.json" keeps that file byte-identical

Scenario: [G4T-FR-02] [Tier C - Integration] A failing suite fails --suites-only and does not record a passing cache
Given the temporary repository of G4T-HP-05 whose "scripts/test_lifecycle_signals.py" now fails
When "bash scripts/verify.sh --suites-only --full" runs there
Then the exit code is 1, stdout contains "FAIL [§11] scripts/test_lifecycle_signals.py" and "FAILED — fix the above before publishing"
And "<git dir>/.verify_tests_tree_cache" does not exist

Scenario: [G4T-FR-03] [Tier C - Integration] A web capability that cannot start still closes its step
Given a fixture repository on branch "epic/demo" whose web provider "pr" profile is ["type_check", "lint", "test_unit"], where "type_check" is the command ["definitely-not-a-binary-g4t"] and the others exit 0
When the runner runs with profile "pr"
Then the web provider status is "BLOCKED", the "type_check" check has status "BLOCKED" with blocker code "binary_execution_blocker", and "test_unit" is skipped with blocker code "skipped_after_failure"
And the run's entry in ".devtool/state/quality_active.json" has a status other than "running" and the event log has a completion message naming "(web-quality:type_check)"

Scenario: [G4T-FR-04] [Tier C - Integration] A corrupt cache record falls back to a live run
Given the fixture repository of G4T-HP-09 after one "epic" run, with the record file overwritten by the bytes "{not json"
When the runner runs with profile "epic"
Then the command executes, the check has status "PASS" and a summary that does not start with "cache_hit", and the record file parses as JSON with a "key" field of 64 hexadecimal characters

Scenario: [G4T-FR-05] [Tier C - Integration] A record whose stored artifact is missing is ignored
Given the fixture repository of G4T-HP-09 after one "epic" run, with the stored copy of "build/cov.xml" deleted from the cache
When the runner runs with profile "epic"
Then the command executes and the check summary does not start with "cache_hit"

Scenario: [G4T-FR-06] [Tier C - Integration] A failing Gate 4 after convergence does not finish the stage
Given the LifecycleRunner setup of G4T-HP-11 where every brief containing "--profile epic" returns verdict "FAIL"
When run() advances from the implementation stage
Then run() returns 1, the final stage is not "awaiting_finish", and sync_gate_ledger was never called for gate 4
```
