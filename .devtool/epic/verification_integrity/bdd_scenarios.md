# BDD Scenarios: Verification Integrity

- **Epic**: `verification_integrity`
- **Prefix**: `VINT`
- **Dimensions**: Happy Path (`HP`), Edge Cases (`EC`), State Transitions (`ST`), Architecture and Isolation (`AR`), Fault Resilience (`FR`)

Every scenario runs against a disposable git repository created in a pytest `tmp_path`. "The fixture
epic" means: a base commit on `main`, an epic branch `epic/demo` checked out in
`<repo>/.worktrees/demo`, a task mirror under `.devtool/epic/demo/`, and committed evidence marking
the task done.

## Table of Contents

- [1. Happy Path Scenarios (HP)](#1-happy-path-scenarios-hp)
- [2. Edge Case and Boundary Scenarios (EC)](#2-edge-case-and-boundary-scenarios-ec)
- [3. State Transition Scenarios (ST)](#3-state-transition-scenarios-st)
- [4. Architecture and Isolation Scenarios (AR)](#4-architecture-and-isolation-scenarios-ar)
- [5. Fault Resilience Scenarios (FR)](#5-fault-resilience-scenarios-fr)

---

## 1. Happy Path Scenarios (HP)

```gherkin
Scenario: [VINT-HP-01] [Tier C - Integration] A genuine RED row is proven and a receipt is written
Given the fixture epic adds "src/calc.py" defining "add" and "tests/test_calc.py" defining "test_add" that asserts add(2, 3) == 5
And task "task_01_calc" has RED row V1 with command "python3 -m pytest -q tests/test_calc.py::test_add"
When "prove_epic_tests.py --epic-dir demo --base main" runs in the epic worktree
Then it exits with code 0 and stdout contains the line "task_01_calc V1 PROVEN"
And the last stdout line is "NEGATIVE_PROOF: status=PASS mode=enforce proven=1 not_proven=0 unprovable=0 blocked=0 exempt=0 cached=no"
And "build/quality/negative_proof.json" has "status" "PASS", rows[0].control_exit 0 and rows[0].revert_exit not equal to 0

Scenario: [VINT-HP-02] [Tier C - Integration] A metadata-only commit reuses the receipt without creating a worktree
Given the proof of VINT-HP-01 has written a receipt
And a commit that changes only ".devtool/epic/demo/review_results.md" is added to the epic branch
When "prove_epic_tests.py --epic-dir demo --base main" runs again
Then it exits with code 0 and the last stdout line ends with "cached=yes"
And no directory "<repo>/.worktrees/demo-proof" was created during the run

Scenario: [VINT-HP-03] [Tier C - Integration] An (amend) bullet authorises a changed assertion and raises the flag
Given "tests/test_legacy.py" exists at the merge base asserting status == 500
And task "task_02_status" lists "- `tests/test_legacy.py` (amend) — BDD-7 changes the status from 500 to 401" under Allowed files
And the epic branch changes that assertion to status == 401
When "audit_epic.py --epic-dir demo --base main" runs
Then the "### Existing tests" section contains "tests/test_legacy.py — amended, authorised by task_02_status: BDD-7 changes the status from 500 to 401"
And stdout contains "Result: PASS" and "HUMAN_READ_REQUIRED: yes reasons=existing-tests-amended"

Scenario: [VINT-HP-04] [Tier C - Integration] A clean epic yields a negative flag
Given the fixture epic adds only a new source file and a new test file, touches no protected path, and has a PASS proof receipt with every row PROVEN
When "audit_epic.py --epic-dir demo --base main --require-proof" runs
Then it exits with code 0 and the "### Existing tests" section body is "None"
And the last two stdout lines are "HUMAN_READ_REQUIRED: no reasons=none" and "EPIC_AUDIT: result=PASS human_read=no"
And "build/quality/epic_audit.json" has "result" "PASS", "human_read" false, "reasons" [] and "head_sha" equal to HEAD

Scenario: [VINT-HP-05] [Tier C - Integration] Gate 4 certification accepts a proof receipt bound to the same code tree
Given "build/quality/gate4_receipt.json" is a PASS epic receipt for HEAD
And "build/quality/negative_proof.json" has status "PASS" and a "code_tree_sha" equal to compute_code_tree_fingerprint at HEAD
When "verify_polyglot_registry.py --mark-gate4-complete" runs at HEAD
Then it exits with code 0, its JSON output has "gate4_complete" true and the Gate 4 receipt on disk has "gate4_complete" true
And calling "mark_gate4_complete_on_receipt" without "require_negative_proof" on a copy of the fixture that has no proof receipt still returns "gate4_complete" true

Scenario: [VINT-HP-06] [Tier A - Unit] The Rust splitter separates a trailing test module
Given Rust source text whose last top-level item is "#[cfg(test)]\nmod tests { ... }" preceded by two production functions
When "split_rust_inline_tests" is called with that text
Then it returns kind "trailing", a production part that ends immediately before "#[cfg(test)]" and a tests part that starts with "#[cfg(test)]" and ends with the final closing brace
And for the same text with a "#[test]" function placed between the two production functions it returns kind "unsplittable"

Scenario: [VINT-HP-07] [Tier C - Integration] The Rust adapter keeps inline tests and the module wiring they need
Given a git fixture whose merge base has "src/lib.rs" containing "pub mod cart;"
And HEAD adds the line "pub mod discount;" to "src/lib.rs" and adds "src/discount.rs" with one production function and a trailing "#[cfg(test)] mod tests"
When "apply_revert" restores the revert set in a detached worktree
Then "src/lib.rs" equals the merge-base content followed by the line "pub mod discount;"
And "src/discount.rs" contains the HEAD test module and does not contain the production function

Scenario: [VINT-HP-08] [Tier C - Integration] run_task_checks prints one verdict line
Given a task with one GREEN row and one TIER-B row that both pass
When "run_task_checks.py verify <task mirror>" runs
Then it exits with code 0 and the last stdout line is "TASK_CHECKS: mode=verify result=PASS passed=3 failed=0 blocked=0 failing=none"

Scenario: [VINT-HP-09] [Tier C - Integration] The final executive report reads its statuses instead of asserting them
Given a runner state with five recorded review findings, a Gate 4 receipt with status "PASS" and "gate4_complete" true, and a "build/quality/epic_audit.json" for HEAD with "human_read" true and "reasons" ["protected-paths-changed"]
When "render_final_executive_report" renders the report
Then the first non-empty line after the title is "HUMAN_READ_REQUIRED: yes reasons=protected-paths-changed"
And the report contains "showing 3 of 5" and does not contain "PASS (Candidate certified)"
And when "build/quality/epic_audit.json" is deleted, that line is "HUMAN_READ_REQUIRED: yes reasons=audit-receipt-missing"
And when "build/quality/gate4_receipt.json" is deleted, the Gate 4 status line contains "UNKNOWN"
```

---

## 2. Edge Case and Boundary Scenarios (EC)

```gherkin
Scenario: [VINT-EC-01] [Tier C - Integration] A vacuous test is reported as not proven
Given the fixture epic adds "src/calc.py" and "tests/test_calc.py" whose "test_add" contains only "assert True"
When "prove_epic_tests.py --epic-dir demo --base main" runs
Then it exits with code 1 and stdout contains "task_01_calc V1 NOT_PROVEN"
And the last stdout line contains "status=FAIL" and "not_proven=1"

Scenario: [VINT-EC-02] [Tier C - Integration] A row that needs a live environment is never executed
Given task "task_01_calc" has RED row V1 whose command appends a line to "<tmp>/ran.log" and whose Needs cell is "TEST_DATABASE_URL"
And the environment variable TEST_DATABASE_URL is set
When "prove_epic_tests.py --epic-dir demo --base main" runs
Then stdout contains "task_01_calc V1 UNPROVABLE needs live environment"
And "<tmp>/ran.log" does not exist and the last stdout line contains "status=PASS" and "unprovable=1"

Scenario: [VINT-EC-03] [Tier C - Integration] A task without RED rows is exempt
Given task "task_03_rename" has no RED row and the line "RED: n/a — pure rename, no behaviour change" under its Verification table
When "prove_epic_tests.py --epic-dir demo --base main" runs
Then stdout contains "task_03_rename - EXEMPT pure rename, no behaviour change" and the last stdout line contains "exempt=1"

Scenario: [VINT-EC-04] [Tier C - Integration] Manifests stay at HEAD while source returns to the merge base
Given the epic branch changes "requirements.txt", "pyproject.toml", "src/calc.py" and "tests/test_calc.py"
When "compute_revert_set" and "apply_revert" run in a detached worktree at HEAD
Then the revert set is exactly ["src/calc.py"]
And "requirements.txt", "pyproject.toml" and "tests/test_calc.py" have their HEAD content while "src/calc.py" has its merge-base content

Scenario: [VINT-EC-05] [Tier A - Unit] The no-tests detector recognises captured runner output
Given the fixtures "cargo_test_no_match.txt" (exit 0), "cargo_nextest_no_match.txt" (exit 4), "pytest_node_missing.txt" (exit 4), "pytest_file_missing.txt" (exit 4) and "pytest_deselected.txt" (exit 5) under "tests/fixtures/vint_runner_output/", each captured from a real runner whose selection matched no test
And the fixtures "pytest_collection_error.txt" (exit 4, ends with "1 error in") and "cargo_test_compile_error.txt" (exit 101) captured from real runners whose test build broke
When "no_tests_ran" is called with each fixture's recorded command, exit code and text
Then it returns True for the five no-match fixtures
And it returns False for the two build-break fixtures and for pytest output containing "1 failed" with exit code 1

Scenario: [VINT-EC-06] [Tier C - Integration] A test that disappears with the code is unprovable, never proven
Given the fixture epic adds "src/calc.py" containing both "add" and a function "test_add_inline"
And task "task_01_calc" has RED row V1 with command "python3 -m pytest -q src/calc.py::test_add_inline"
When "prove_epic_tests.py --epic-dir demo --base main" runs
Then stdout contains "task_01_calc V1 UNPROVABLE tests removed with the code"
And the last stdout line contains "status=PASS", "proven=0" and "unprovable=1"

Scenario: [VINT-EC-07] [Tier A - Unit] Appending to a pre-existing test file is not a modification
Given "tests/test_legacy.py" exists at the merge base with two test functions
And HEAD appends a third test function and changes no existing line
When "existing_test_modifications" compares the merge base with HEAD
Then it returns an empty list

Scenario: [VINT-EC-08] [Tier A - Unit] An added skip marker counts as a modification
Given "tests/test_legacy.py" exists at the merge base
And HEAD inserts the line "@pytest.mark.skip" above an existing test function and deletes no line
When "existing_test_modifications" compares the merge base with HEAD
Then it returns one entry with path "tests/test_legacy.py" and kind "skip-marker"

Scenario: [VINT-EC-09] [Tier A - Unit] Deletions, renames and changed lines are modifications and whitespace is not
Given pre-existing test files "tests/test_a.py", "tests/test_b.py", "tests/test_c.py" and "tests/test_d.py"
And HEAD changes one assertion in test_a, deletes test_b, renames test_c to "tests/test_c2.py" and re-indents one blank line in test_d
When "existing_test_modifications" compares the merge base with HEAD
Then it returns kinds "changed-lines" for test_a, "deleted" for test_b and "renamed" for test_c
And it returns no entry for test_d

Scenario: [VINT-EC-10] [Tier C - Integration] The designer check rejects a malformed (amend) bullet
Given four task files whose Allowed files contain respectively "- `tests/test_x.py` (amend)", "- `tests/test_new.py` (new) (amend) — reason", "- `tests/missing.py` (amend) — reason" and "- `src/calc.py` (amend) — reason"
When "check_task_contract.py --design" runs on each
Then each run exits with code 1 and the outputs contain respectively "(amend) requires a reason", "(amend) cannot be combined with (new)", "(amend) path does not exist" and "(amend) path is not a test"

Scenario: [VINT-EC-11] [Tier C - Integration] A RED row whose command cannot run fails
Given a task whose RED row V1 has command "definitely-not-a-command --version" and Expect "exit non-zero"
When "run_task_checks.py red <task mirror>" runs
Then it exits with code 1 and stdout contains "V1 RED FAIL command could not run (exit 127)"

Scenario: [VINT-EC-12] [Tier C - Integration] An exempt task raises the flag only when it changed source
Given epic A whose only task is exempt and changed "src/core.py"
And epic B whose only task is exempt and changed only "docs/guide.md"
When "audit_epic.py" runs for each epic with a PASS proof receipt
Then epic A prints "HUMAN_READ_REQUIRED: yes reasons=unproven-production-change"
And epic B prints "HUMAN_READ_REQUIRED: no reasons=none"

Scenario: [VINT-EC-13] [Tier A - Unit] A control run that ran no tests is blocked, never proven
Given a proof unit with command "cargo test --lib vint_no_match"
And a control result built from the fixture "cargo_test_no_match.txt" (exit 0) and a revert result built from the fixture "cargo_test_compile_error.txt" (exit 101)
When "prove_epic_tests.classify" classifies the unit
Then it returns status "BLOCKED" with detail "control ran no tests"

Scenario: [VINT-EC-14] [Tier A - Unit] A Rust row is unprovable when an unsplittable file was reverted whole
Given a proof unit with command "cargo test -p cart --lib pricing", a control result with exit 0 whose output contains "running 2 tests", and a revert result built from the fixture "cargo_test_compile_error.txt" (exit 101)
When "prove_epic_tests.classify" classifies the unit with unsplittable paths ["src/pricing.rs"]
Then it returns status "UNPROVABLE" with detail "unsplittable inline tests reverted: src/pricing.rs"
And with no unsplittable path the same inputs return status "PROVEN"
And a unit with command "python3 -m pytest -q tests/test_calc.py::test_add", control exit 0 and revert exit 1 returns status "PROVEN" for unsplittable paths ["src/pricing.rs"]

Scenario: [VINT-EC-15] [Tier A - Unit] The lock covers configured test globs and unsplittable Rust files
Given a repository whose python provider manifest under ".agents/quality/" declares test_routing.canonical_test_globs ["checks/**/*.py"]
And pre-existing files "checks/case_math.py", "src/pricing.rs" with a "#[test]" function between two production functions, and "src/cart.rs" with one trailing "#[cfg(test)] mod tests"
And HEAD changes one assertion in "checks/case_math.py", one line of the last production function in "src/pricing.rs" and one line of the production part of "src/cart.rs"
When "existing_test_modifications" compares the merge base with HEAD
Then it returns exactly two entries: "checks/case_math.py" with kind "changed-lines" and "src/pricing.rs" with kind "changed-lines"

Scenario: [VINT-EC-16] [Tier C - Integration] A configured test glob keeps a file out of the revert set
Given a repository whose python provider manifest under ".agents/quality/" declares test_routing.canonical_test_globs ["checks/**/*.py"]
And the epic branch changes "checks/case_math.py" and "src/calc.py"
When "compute_revert_set" runs for the merge base and HEAD
Then the revert paths are exactly ["src/calc.py"] and the kept paths contain "checks/case_math.py"

Scenario: [VINT-EC-17] [Tier A - Unit] The proof_keep_globs override is part of the provider contract
Given the six provider schemas "skills/<stack>-quality-check/resources/schemas/<stack>-quality.schema.json"
And a repository whose rust provider manifest declares "proof_keep_globs": ["Cargo.toml", "deny.toml"]
When the schemas are read, "validate_additive_provider_fields" validates the manifest and "proof_keep_globs" is called for the repository
Then every schema declares the top-level property "proof_keep_globs" with type "array" and string items
And the validator returns no finding for the list and one finding with code "invalid_proof_keep_globs" for the value "Cargo.toml"
And the returned globs contain "deny.toml" and "pyproject.toml" and do not contain "Cargo.lock"

Scenario: [VINT-EC-18] [Tier C - Integration] A Rust source file matched by a configured test glob stays production code
Given a repository whose rust provider manifest under ".agents/quality/" declares test_routing.canonical_test_globs ["crates/*/src/**/*.rs", "crates/*/tests/**/*.rs"]
And pre-existing files "crates/core/src/price.rs" with one production function followed by one trailing "#[cfg(test)] mod tests", and "crates/core/tests/price_it.rs"
And the epic branch changes one line of the production function in "crates/core/src/price.rs" and one assertion in "crates/core/tests/price_it.rs"
When "compute_revert_set" and "existing_test_modifications" run for the merge base and HEAD
Then the revert paths contain "crates/core/src/price.rs" and the kept paths contain "crates/core/tests/price_it.rs"
And "existing_test_modifications" returns exactly one entry: "crates/core/tests/price_it.rs" with kind "changed-lines"
```

---

## 3. State Transition Scenarios (ST)

```gherkin
Scenario: [VINT-ST-01] [Tier C - Integration] A code change after the proof invalidates the receipt
Given a PASS proof receipt bound to the code tree of commit C1
And commit C2 changes "src/calc.py" on the epic branch and a PASS Gate 4 receipt exists for C2
When "verify_polyglot_registry.py --mark-gate4-complete" runs at C2
Then it exits with code 1 and its JSON output has status "FAIL" with a "reason" that starts with "negative_proof_stale"
And the Gate 4 receipt on disk does not have "gate4_complete" true

Scenario: [VINT-ST-02] [Tier C - Integration] An (amend) bullet added after task creation is disclosed
Given task "task_02_status" was committed without an (amend) bullet
And a later commit adds "- `tests/test_legacy.py` (amend) — BDD-7 changes the status from 500 to 401" to its Allowed files
When "audit_epic.py --epic-dir demo --base main" runs
Then the "### Grader amendments" section contains "task_02_status: amended since creation" and a diff line starting with "+`tests/test_legacy.py` (amend)"

Scenario: [VINT-ST-03] [Tier C - Integration] Report mode discloses a failed proof without blocking certification
Given ".agents/quality/check_quality.json" contains "verification_integrity": "report"
And the fixture epic contains the vacuous test of VINT-EC-01
When "prove_epic_tests.py", "audit_epic.py --require-proof" and "verify_polyglot_registry.py --mark-gate4-complete" run in that order
Then the proof exits with code 0 and its last line contains "status=FAIL mode=report"
And the audit prints "Result: PASS" and "HUMAN_READ_REQUIRED: yes reasons=integrity-report-mode"
And the Gate 4 receipt has "gate4_complete" true

Scenario: [VINT-ST-04] [Tier C - Integration] Enforce mode certifies a sound epic and rejects it after an unauthorised test edit
Given the fixture epic of VINT-HP-01 in enforce mode with a PASS Gate 4 receipt
When the proof, the audit with "--require-proof" and "verify_polyglot_registry.py --mark-gate4-complete" run in that order
Then all three succeed and the Gate 4 receipt has "gate4_complete" true
And when a new commit changes an assertion in pre-existing "tests/test_legacy.py" with no (amend) bullet, the audit exits with code 1 and lists "tests/test_legacy.py — unauthorised (changed-lines)"

Scenario: [VINT-ST-05] [Tier C - Integration] A review-fix commit that edits a pre-existing test is caught by the audit
Given every task of the fixture epic is done and none lists an (amend) bullet
And a commit titled "[DEMO] Fix review finding" that touches no evidence file deletes one assertion from pre-existing "tests/test_legacy.py"
When "audit_epic.py --epic-dir demo --base main" runs
Then it exits with code 1 and the "### Existing tests" section contains "tests/test_legacy.py — unauthorised (changed-lines)"

Scenario: [VINT-ST-06] [Tier C - Integration] A missing receipt fails the audit only when the proof is required
Given the fixture epic has no "build/quality/negative_proof.json"
When "audit_epic.py --epic-dir demo --base main" runs with and without "--require-proof"
Then with the flag it exits with code 1 and the "### Negative proof" section contains "missing receipt"
And without the flag it exits with code 0 and the section contains "not run"

Scenario: [VINT-ST-07] [Tier C - Integration] A blocked receipt is never reused
Given the proof of VINT-FR-06 has written a receipt with status "BLOCKED" for a dirty epic worktree
And the uncommitted change is discarded, so HEAD and the task rows are the same as in that run
When "prove_epic_tests.py --epic-dir demo --base main" runs again
Then the last stdout line contains "status=PASS" and ends with "cached=no"
And "build/quality/negative_proof.json" has "status" "PASS"

Scenario: [VINT-ST-08] [Tier C - Integration] The runner's fast path refuses a certified receipt that has no proof
Given a runner for epic "demo" whose worktree has a Gate 4 receipt with "gate4_complete" true, a converged review record, one metadata-only commit after certification and no "build/quality/negative_proof.json"
When "_try_fast_path_gate4_rebind" runs
Then it returns False with a reason that starts with "audit_epic_failed" and the receipt's "repository_sha" is unchanged
And after "prove_epic_tests.py --epic-dir demo --base main" has written a PASS receipt, it returns True and the receipt's "repository_sha" equals HEAD

Scenario: [VINT-ST-09] [Tier C - Integration] The final report does not repeat a status from another code tree
Given Gate 4, proof and audit receipts that all record PASS and are bound to the code tree of commit C1
And commit C2 changes "src/calc.py"
When "render_final_executive_report" renders the report at C2
Then the Gate 4 status line and the Negative Proof line both contain "UNKNOWN (stale receipt)" and the flag line is "HUMAN_READ_REQUIRED: yes reasons=audit-receipt-missing"
And when C2 instead changes only ".devtool/GATE_LEDGER.md", both status lines contain "PASS" and the flag line is the one recorded in the audit receipt
```

---

## 4. Architecture and Isolation Scenarios (AR)

```gherkin
Scenario: [VINT-AR-01] [Tier C - Integration] The proof worktree lives under .worktrees and is gone afterwards
Given a repository with an epic worktree at "<repo>/.worktrees/demo"
When the "proof_worktree" context manager is entered for epic "demo" and then exited
Then inside the context the worktree path is "<repo>/.worktrees/demo-proof" and its HEAD equals the epic HEAD in detached state
And after exit "git worktree list" shows no path ending in "demo-proof" and the directory does not exist
And "git -C <repo>/.worktrees/demo status --porcelain" is empty with HEAD unchanged

Scenario: [VINT-AR-02] [Tier C - Integration] Caches are seeded from the epic worktree through the pool helper
Given "link_shared_caches" is replaced by a spy that records its arguments and returns ["target"]
When the "proof_worktree" context manager is entered
Then the spy was called exactly once with the epic worktree as source and "<repo>/.worktrees/demo-proof" as destination
And the yielded workspace reports cache_seed "seeded" and cache_mounts ["target"]
And when the spy returns an empty list, the workspace reports cache_seed "cold" and stderr contains "proof cache seed is cold"

Scenario: [VINT-AR-03] [Tier C - Integration] All control runs finish before the tree is reverted
Given three done tasks, each with one RED row whose command appends its row label and the output of "test -f src/calc.py && echo present || echo absent" to "<tmp>/order.log"
When "prove_epic_tests.py --epic-dir demo --base main" runs
Then "<tmp>/order.log" has six lines where the first three end with "present" and the last three end with "absent"

Scenario: [VINT-AR-04] [Tier C - Integration] The SCOPE row rejects an unauthorised edit and the opt-in cannot be self-granted
Given a task whose Allowed files list "tests/test_legacy.py" without (amend) and a working tree that changes an assertion in that pre-existing file
When "run_task_checks.py verify <task mirror>" runs
Then it exits with code 1 and stdout contains "existing test modified without (amend): tests/test_legacy.py"
And when the implementer adds "(amend) — because" to the bullet in ".devtool/features/<task>.md" only, the next run exits with code 2 and stderr contains "TASK_TAMPERED_ERROR"

Scenario: [VINT-AR-05] [Tier C - Integration] Reviewer and verifier briefs forbid implementer narrative
When "resume_context.py --emit-prompt brief --brief-role task-reviewer" and "--brief-role gate4-verifier" are emitted for epic "demo"
Then both outputs contain "Ignore any narrative of what was implemented; read the diff."
And the gate4-verifier output names "d3nexus prove-tests" before "audit_epic.py" and requires quoting the "NEGATIVE_PROOF:" and "EPIC_AUDIT:" lines verbatim
```

---

## 5. Fault Resilience Scenarios (FR)

```gherkin
Scenario: [VINT-FR-01] [Tier C - Integration] A command that cannot run is blocked, never proven
Given task "task_01_calc" has RED row V1 with command "definitely-not-a-command tests/test_calc.py"
When "prove_epic_tests.py --epic-dir demo --base main" runs
Then it exits with code 1 and stdout contains "task_01_calc V1 BLOCKED control failed: exit 127"
And the last stdout line contains "status=BLOCKED", "proven=0" and "blocked=1"

Scenario: [VINT-FR-02] [Tier C - Integration] A row that exceeds its timeout is blocked
Given task "task_01_calc" has RED row V1 with command "sleep 30"
When "prove_epic_tests.py --epic-dir demo --base main --row-timeout 1" runs
Then it finishes in under 15 seconds and stdout contains "task_01_calc V1 BLOCKED control failed: timeout after 1 s"

Scenario: [VINT-FR-03] [Tier C - Integration] A blocked disk budget stops before any worktree exists
Given "check_disk_budget" reports status "BLOCK" for the repository
When the "proof_worktree" context manager is entered
Then it raises ProofBlocked with reason "disk budget" and "git worktree list" is unchanged

Scenario: [VINT-FR-04] [Tier C - Integration] A worktree left by a crashed run is replaced
Given a registered worktree already exists at "<repo>/.worktrees/demo-proof" at an older commit with an untracked file inside
When the "proof_worktree" context manager is entered
Then the old worktree is removed and a new detached worktree at the current epic HEAD exists at the same path without the untracked file

Scenario: [VINT-FR-05] [Tier C - Integration] An exception during the runs still removes the worktree and writes no receipt
Given the revert step raises an unexpected OSError
When "prove_epic_tests.py --epic-dir demo --base main" runs
Then it exits with a non-zero code, "<repo>/.worktrees/demo-proof" does not exist and "build/quality/negative_proof.json" does not exist

Scenario: [VINT-FR-06] [Tier C - Integration] A dirty candidate worktree is refused
Given the epic worktree has an uncommitted change to "src/calc.py"
When "prove_epic_tests.py --epic-dir demo --base main" runs
Then it exits with code 1, the last stdout line contains "status=BLOCKED" and stdout contains "working tree not clean"
And no directory "<repo>/.worktrees/demo-proof" was created

Scenario: [VINT-FR-07] [Tier C - Integration] A failed state probe blocks every row of that stack
Given a revert adapter whose state probe exits with code 1 after the revert is applied
When "prove_epic_tests.py --epic-dir demo --base main" runs on an epic with two RED rows of that stack
Then both rows are reported "BLOCKED revert state invalid" and no revert run is executed

Scenario: [VINT-FR-08] [Tier C - Integration] A corrupt receipt is treated as absent
Given "build/quality/negative_proof.json" contains the text "{not json"
When "verify_polyglot_registry.py --mark-gate4-complete" runs at HEAD with a PASS Gate 4 receipt
Then it exits with code 1 and its JSON output has status "FAIL" with "reason" equal to "negative_proof_missing"

Scenario: [VINT-FR-09] [Tier C - Integration] An unsplittable Rust file is reverted whole
Given a git fixture where HEAD modifies "src/pricing.rs", which has a "#[cfg(test)]" function in the middle of the file followed by production code
When "apply_revert" restores the revert set
Then "src/pricing.rs" is byte-identical to its merge-base content

Scenario: [VINT-FR-10] [Tier C - Integration] The integrity mode is validated and defaults to enforce
Given three registries: one without the key, one with "verification_integrity": "report" and one with "verification_integrity": "audit"
When "validate_quality_contract.validate_registry" validates each and "read_integrity_mode" is called for each
Then the modes are "enforce", "report" and "enforce"
And validation of the first two reports no finding whose field is "verification_integrity"
And validation of the third reports a finding with code "invalid_verification_integrity"

Scenario: [VINT-FR-11] [Tier C - Integration] A certified receipt cannot be rebound without a proof
Given a Gate 4 receipt with "gate4_complete" true bound to commit C1, as an earlier release would have certified it, and no "build/quality/negative_proof.json"
And commit C2 changes only ".devtool/epic/demo/review_results.md"
When "verify_polyglot_registry.py --rebind-if-code-unchanged --base-ref main" runs at C2
Then it exits with code 1, its JSON output has "rebound" false and "reason" "negative_proof_missing", and the receipt's "repository_sha" is still C1
And after a PASS proof receipt bound to the same code tree is written, the same command exits with code 0 and the receipt's "repository_sha" is C2
And in a copy of the fixture whose registry sets "verification_integrity": "report" and that has no proof receipt, the command exits with code 0
```
