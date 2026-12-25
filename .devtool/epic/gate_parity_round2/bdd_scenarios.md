# Gate Parity, Round 2 — BDD Scenarios

## Table of Contents

- [Happy Path (HP)](#happy-path-hp)
- [Edge Cases and Boundary Conditions (EC)](#edge-cases-and-boundary-conditions-ec)
- [State Transitions and Multi-Step Flows (ST)](#state-transitions-and-multi-step-flows-st)
- [Architectural and Boundary Rules (AR)](#architectural-and-boundary-rules-ar)
- [Fault Injection and Rejection Paths (FR)](#fault-injection-and-rejection-paths-fr)

In every scenario "the temporary home" is a folder under the test's temporary directory that the test sets as "REAL_HOME" and "HOME". "A quality repository" is a temporary git repository on the branch "main" with the file "src/app.py", a ".gitignore" for "build/", ".devtool/state/" and ".devtool/logs/", and a registry ".agents/quality/check_quality.json" with the one provider "python", whose checks are short Python commands; the profile "epic" holds all of them. "base-gate" is the script "base_gate.py", started in that repository with "--base main". "The store" is the folder "d3nexus/base-gate" in the git common directory of the repository. "The epic branch" is "epic/demo", cut from "main", with the epic folder ".devtool/epic/demo". "The receipt" is "build/quality/gate4_receipt.json", "an epic run" is "verify_polyglot_registry.py .agents/quality/check_quality.json --profile epic --execute --base-ref main", and "the proof" is a passing "build/quality/negative_proof.json" for the code of HEAD. "The audited epic" is an epic "demo" on the epic branch of such a repository, whose one task "task_01_app" changes "src/app.py", is done and has its evidence, so that "audit_epic.py --require-proof" passes. "A recorded review" is a passing round for HEAD in ".devtool/epic/demo/review_results.md", written by the stub reviewer and committed. "The wrapper" is a script "scripts/run_web_e2e.py" of the repository that starts the command behind its option "--test-cmd", as the script of the web project does. "The demo task" is a task of a temporary epic that covers "DEMO-HP-01" with one test in "tests/test_app_integration.py". No scenario starts a real agent.

## Happy Path (HP)

```gherkin
Scenario: [GPR-HP-01] [Tier C - Integration] the base is tested once and the result is reused
Given a quality repository whose check "test" appends one line to a counter file and passes
When "base-gate run" runs twice
Then both runs exit 0 and print exactly "BASE_GATE: PASS", the counter file holds one line, and the store holds one JSON file with "verdict" equal to "PASS", an empty "red" list, "source" equal to "run" and "base_sha" equal to the commit of "main"

Scenario: [GPR-HP-02] [Tier C - Integration] a second test with the same scenario ID stops the task at its done gate
Given the demo task with a passing RED record, a fixed source file, and two test functions "test_demo_hp_01_app" and "test_demo_hp_01_other" in its test file
When "run_task_checks.py verify" and then "run_task_checks.py status" run
Then "status" exits with a code other than 0 and prints "condition 6: DEMO-HP-01: duplicate scenario ID tagged on 2 distinct test cases (tests.test_app_integration::test_demo_hp_01_app, tests.test_app_integration::test_demo_hp_01_other)"

Scenario: [GPR-HP-03] [Tier C - Integration] the full gate before the review is completed by the command that checks the review
Given the audited epic with a passing epic run and the proof
When "--mark-pre-review-complete --base-ref main" runs, a recorded review follows, and "--finalize-pre-review --epic-dir demo --base-ref main" runs
Then both commands exit 0; after the first the receipt has "pre_review_complete" true, "gate4_complete" false and no "gate4_completed_at"; after the second it has "gate4_complete" true, a "gate4_completed_at", "repository_sha" equal to HEAD and "rebound_from_sha" equal to the commit before the review

Scenario: [GPR-HP-04] [Tier C - Integration] a Playwright spec that a row repeats three times passes the design check
Given a repository with the wrapper, a task that changes "tests/e2e/a.spec.ts", which imports "@playwright/test", and seven variants of its row: GREEN with "playwright test tests/e2e/a.spec.ts --repeat-each=3", GREEN with the same command behind "npx --no-install", behind "npm --prefix apps/web exec --" and, as "node node_modules/@playwright/test/cli.js test", through "node", TIER-C with the same command and "--repeat-each 3", GREEN with "python3 scripts/run_web_e2e.py --cwd . --test-cmd npx --no-install playwright test tests/e2e/a.spec.ts --repeat-each=3", and GREEN with "playwright test --repeat-each=3" without a file
When "check_task_contract.py --design" checks each variant
Then no output contains "that no GREEN or TIER-C row repeats"

Scenario: [GPR-HP-05] [Tier C - Integration] a review without code changes needs no second gate
Given a runner at the stage "implementation" in the audited epic, whose implementation step commits the code and finishes the task, whose verifier stub does an epic run and writes the proof, and whose reviewer stub leaves a recorded review
When "LifecycleRunner.run" runs
Then it returns 0 at the stage "awaiting_finish"; the order of events is implementation, one verifier brief with "--critic-not-due", review, audit, ledger entry for Gate 4; the brief contains "--profile epic --execute"; and the receipt has "gate4_complete" and "pre_review_complete" true and a "rebound_from_sha"

Scenario: [GPR-HP-06] [Tier C - Integration] readiness shows the stored result of the base
Given an epic that passes readiness, and three states of the store: no result, a stored PASS, and a stored result with the red check "python:test" while the HLD holds "Base gate owner: python:test -> task_02"
When "check_epic_readiness.py demo" runs in each state
Then each run exits 0 and prints "R11 PASS", followed by "R11 NOTE BASE_GATE: UNKNOWN (no stored result for this code)", "R11 NOTE BASE_GATE: PASS" and "R11 NOTE BASE_GATE: RED python:test (owner task_02)" in this order of the states

Scenario: [GPR-HP-07] [Tier C - Integration] the texts tell the orchestrator to test the base, to mark the receipt and to complete it after the review
Given the files "skills/dev-implementation/SKILL.md", "skills/dev-implementation/references/entry-point-and-resume.md", "skills/quality_check/SKILL.md", "skills/dev-lifecycle/references/orchestration-roles.md", "skills/cross-model-review/SKILL.md" and "README.md"
When the test reads them
Then the first names "d3nexus base-gate run --base develop --epic-dir <epic_dir>", "--mark-pre-review-complete", "--finalize-pre-review --epic-dir <epic_dir>" and "--mark-gate4-complete"; the second has the heading "## Base Gate" and names "Base gate owner: <provider>:<capability> -> task_NN", "--force" and the four words "PASS", "RED", "UNKNOWN" and "NOT_CONFIGURED" after "BASE_GATE: "; the third, the fourth and the fifth name "--finalize-pre-review"; the third also names "--mark-pre-review-complete"; the fourth and the sixth name "d3nexus base-gate run"

Scenario: [GPR-HP-08] [Tier C - Integration] an epic repairs a red base and leaves a green one behind
Given the audited epic before its task is done, in a repository whose check "test" fails until "src/app.py" holds "VALUE = 2" and counts its runs
When "base-gate run --epic-dir demo" runs, the HLD gains "Base gate owner: python:test -> task_01", "base-gate show --epic-dir demo" runs, the task repairs the file and is done, an epic run passes, the receipt is marked with "--mark-pre-review-complete", a recorded review follows, "--finalize-pre-review --epic-dir demo" completes the receipt, and "integrate_branch.py land --allow-open-epic demo" lands the branch
Then the first command exits 1 and the second exits 0 with "BASE_GATE: RED python:test (owner task_01)", the landing exits 0 with "base_gate" equal to "base-gate: stored", and "base-gate show" afterwards prints "BASE_GATE: PASS" while the counter did not change after the epic run
```

## Edge Cases and Boundary Conditions (EC)

```gherkin
Scenario: [GPR-EC-01] [Tier C - Integration] a stored result that cannot be trusted counts as unknown
Given a stored PASS whose file the test changes in four cases: "finished_at" eight days ago, "finished_at" one hour in the future, "kit_version" equal to "0.0.1", and the content "not json"
When "base-gate show" runs in each case
Then each run exits 0; the first two print "BASE_GATE: UNKNOWN (the stored result is not from the last 7 days)", the third prints "BASE_GATE: UNKNOWN (stored by kit 0.0.1, the running kit is " with the version of the kit, and the fourth prints "BASE_GATE: UNKNOWN (the stored result is unreadable)"

Scenario: [GPR-EC-02] [Tier C - Integration] cases and repeats of one test are not duplicates
Given the demo task whose one test function "test_demo_hp_01_app" is parametrised with three values, and a JUnit report in which the case "[DEMO-HP-01] opens" of "tests/integration/a.spec.ts" appears three times
When the task runs through "verify" and "status", and "check_bdd_traceability.py tests --results" reads the report
Then "status" prints "done gate: PASS", and the second command exits 0 without the word "duplicate"

Scenario: [GPR-EC-03] [Tier C - Integration] only the full profile admits the first review round
Given the epic branch with a passing receipt for HEAD, first of the profile "pr" and then of the profile "epic"
When "run_external_review.py run --epic-dir demo --base main" runs with a stub reviewer in each case
Then the first run exits 2, starts no reviewer, and stderr contains "no passing epic quality receipt for HEAD" and "--profile epic --execute --base-ref main"; the second run starts the reviewer

Scenario: [GPR-EC-04] [Tier C - Integration] a new package grounds its own files and nothing else does
Given a repository with the folders "crates/core" and "src", and four "Allowed files" lists of new files: "crates/api/Cargo.toml" with "crates/api/src/http/routes/users.rs"; "crates/api/src/http/routes/users.rs" alone; "src/new.py" with "src/x/y/z.py"; and "new.py" with "x/y/z/w.py"
When "check_task_contract.py --design" checks each list
Then the first list has no finding about a missing directory, and the other three have "crates/api/src/http/routes/users.rs (new) has no parent or grandparent directory", "src/x/y/z.py (new) has no parent or grandparent directory" and "x/y/z/w.py (new) has no parent or grandparent directory"

Scenario: [GPR-EC-05] [Tier C - Integration] a base that cannot be read does not stop the runner
Given the runner of "GPR-HP-05" whose "base_gate_run" raises an OSError with the text "disk gone"
When "LifecycleRunner.run" runs
Then stdout contains "BASE_GATE: UNKNOWN (disk gone)", the implementation step runs, and the run returns 0 at the stage "awaiting_finish"

Scenario: [GPR-EC-06] [Tier C - Integration] readiness refuses a red check without a real owner
Given an epic that passes readiness, and three cases: a stored red "python:test" and no owner line; the same with "Base gate owner: python:test -> task_09", a task that does not exist; and a stored PASS with that same line
When "check_epic_readiness.py demo" runs in each case
Then each run exits 1; the first prints "R11 FAIL python:test is red on the base and has no owner", and the other two print "R11 FAIL python:test: owner task_09 is not a task of this epic"

Scenario: [GPR-EC-07] [Tier C - Integration] the edited texts keep their size limits and their links
Given the 20 text files of the epic
When the test measures them and runs "check_document.py" over all of them
Then "rules/CRITICAL_RULES.md" holds at most 8192 bytes and 1000 words, "skills/dev-lifecycle/SKILL.md" at most 2495 words, "skills/dev-implementation/SKILL.md" at most 4470 words, and "check_document.py" exits 0

Scenario: [GPR-EC-08] [Tier C - Integration] a repeated report still shows a second test with the same ID
Given a JUnit report with three repeats each of "test_demo_hp_01_x" and "test_demo_hp_01_y", written as "[1]", "[2]" and "[3]" behind the names
When "check_bdd_traceability.py tests --results" reads it
Then it exits 1 and prints "DEMO-HP-01: duplicate scenario ID tagged on 2 distinct test cases"
```

## State Transitions and Multi-Step Flows (ST)

```gherkin
Scenario: [GPR-ST-01] [Tier C - Integration] a red result stays until the code changes or a forced run replaces it
Given a quality repository whose check "test" fails until a flag file outside the repository exists
When "base-gate run" runs, a commit adds ".devtool/notes.md", "base-gate show" runs, the flag file is created, "base-gate run" runs, "base-gate run --force" runs, a commit changes "src/app.py", and "base-gate show" runs
Then the first three commands exit 1 with the first line "BASE_GATE: RED python:test", the forced run exits 0 with "BASE_GATE: PASS", and the last command exits 0 with "BASE_GATE: UNKNOWN (no stored result for this code)"

Scenario: [GPR-ST-02] [Tier C - Integration] a contract acknowledgement between RED and verify keeps the RED proof
Given the demo task with a passing RED record, and three cases of a commit before "verify": ".agents/contract_sync.json" alone, the same file with ".devtool/epic/demo/notes.md", and the same file with "src/other.py"
When the source file is fixed and "verify" and "status" run in each case
Then the first two cases print "done gate: PASS", and the third prints "condition 5: red and verify were recorded on different commits"

Scenario: [GPR-ST-03] [Tier C - Integration] nobody takes the gate before the review for the final one
Given the audited epic with a passing epic run and the proof
When "--mark-pre-review-complete" runs, a recorded review follows, and "--finalize-pre-review --epic-dir demo" runs
Then "_is_gate4_receipt_certified_for_head" of "sync_task_status.py" and "_has_valid_post_rebase_receipt" of "integrate_branch.py" return False after the mark and after the review, and True after the last command

Scenario: [GPR-ST-04] [Tier C - Integration] a task that promises to delete a file is done only when the file is gone
Given the demo task with the additional bullet "`src/old.py` (delete)" and the committed file "src/old.py"
When "verify" and "status" run with the file in place, the file is deleted, "verify" runs again, the Definition of Done is ticked and "status" runs
Then the first "status" prints "condition 10: (delete) path still exists: src/old.py", and the second prints "done gate: PASS"

Scenario: [GPR-ST-05] [Tier C - Integration] a review that changes code leads to a second full gate
Given the runner of "GPR-HP-05" whose reviewer stub also commits a change to "src/app.py"
When "LifecycleRunner.run" runs
Then it returns 0; the order of events is implementation, verifier brief with "--critic-not-due", review, verifier brief without it, ledger entry for Gate 4; and the two briefs are equal except for " --critic-not-due" and the attempt number

Scenario: [GPR-ST-06] [Tier C - Integration] a landing stores the result for the next epic
Given the epic branch with a passing epic run, the proof and a receipt marked with "--mark-gate4-complete"
When "integrate_branch.py land --base main --verified <HEAD> --format json" runs and then "base-gate show" runs
Then the landing exits 0 with "base_gate" equal to "base-gate: stored", "base-gate show" prints "BASE_GATE: PASS", and the stored file has "source" equal to "land" and "base_sha" equal to the new commit of "main"

Scenario: [GPR-ST-07] [Tier C - Integration] the texts hold the three missing routes of Stage 3
Given the files "skills/dev-lifecycle/references/orchestration-roles.md", "skills/dev-implementation/references/worker-execution-rules.md" and "skills/finishing-a-development-branch/SKILL.md"
When the test reads them
Then the first names "A fixer that needs a new `(amend)` bullet" and "A blocker that contradicts a frozen fact"; the second names "The order is fixed: the fixer stops" and "A commit of `.agents/contract_sync.json`"; the third names "`base_behind` is the number of commits on the base that the branch lacks"

Scenario: [GPR-ST-08] [Tier C - Integration] the next epic starts from the stored result in its own worktree
Given a quality repository with a counting check, a stored PASS, and a linked git worktree on a new branch "epic/next"
When "base-gate run" runs in the linked worktree, and then "base-gate run --force" runs there
Then both exit 0 with "BASE_GATE: PASS", the counter does not change in the first run and grows by one line in the second, and the store still holds one JSON file

Scenario: [GPR-ST-09] [Tier C - Integration] two worktrees with the same code run one after the other
Given a quality repository with a linked git worktree, and a counting check that waits for a flag file and fails from its second run on
When "base-gate run" starts in the repository, a second "base-gate run" starts in the worktree while the check of the first one waits, and the flag file is created; and the same in a new repository with "--force" for the second run
Then in both cases the second prints "base-gate: waiting for a run of the same code" on stderr before the flag file exists, and the first exits 0 with "BASE_GATE: PASS"; without "--force" the second exits 0 with "BASE_GATE: PASS" and the counter holds one line; with it the second exits 1 with the first line "BASE_GATE: RED python:test", the counter holds two lines, and the one stored result has the verdict "RED"

Scenario: [GPR-ST-10] [Tier C - Integration] a landing neither waits for a base run nor replaces a newer result
Given the epic branch with a passing epic run, the proof and a receipt marked with "--mark-gate4-complete", and a "base-gate run --base epic/demo" in a second worktree of the same commit, whose check waits for a flag file
When "integrate_branch.py land --base main --verified <HEAD> --format json" runs, the flag file is created, the base run ends, and "base-gate store --base main" runs
Then the landing exits 0 with "base_gate" equal to "base-gate: a run for the code of main is in progress" while the check still waits, the one stored result has "source" equal to "run", and the last command exits 0 and prints "base-gate: a newer result is stored"
```

## Architectural and Boundary Rules (AR)

```gherkin
Scenario: [GPR-AR-01] [Tier C - Integration] a base run lists every red check and leaves the receipt and the checkout alone
Given a quality repository whose check "lint" prints "lint boom" and fails, whose check "test" prints thirty rows and "test boom" and fails, and whose receipt holds the bytes '{"status": "PASS"}'
When "base-gate run" runs
Then it exits 1 with the first line "BASE_GATE: RED python:lint, python:test", the receipt holds the same bytes, "git status --porcelain" prints nothing, and the stored file holds at most ten output lines for each check, with "lint boom" for the first and "test boom" for the second

Scenario: [GPR-AR-02] [Tier C - Integration] the done gate and the final gate give the same answer about a duplicate
Given the report of "GPR-HP-02" with the two test cases for "DEMO-HP-01"
When "check_bdd_traceability.py tests --results" reads it
Then it exits 1 and prints the text that "status" prints after "condition 6: "

Scenario: [GPR-AR-03] [Tier C - Integration] no other command completes the receipt of the gate before the review
Given the audited epic with a passing epic run and the proof, first without any mark, and then marked with "--mark-pre-review-complete" and followed by a commit that adds ".devtool/GATE_LEDGER.md"
When "--rebind-if-code-unchanged --profile epic --base-ref main" runs in each case, and "--mark-gate4-complete --base-ref main" runs in the second
Then the two rebinds exit 1 with the status "REBIND_INELIGIBLE" and the reason "gate4_incomplete", the mark exits 1 with the reason "pre_review_receipt: run --finalize-pre-review after the review, or the epic profile again", and the receipt is byte-identical after each of the three calls

Scenario: [GPR-AR-04] [Tier C - Integration] the repeat rule covers Playwright specs of new designs only
Given a task that changes "src/a.test.ts", which imports "vitest"; a task whose only spec is "`tests/e2e/a.spec.ts` (delete) (amend) — replaced"; and a task that changes a Playwright spec and has no repeating row
When "check_task_contract.py --design" checks the first two, and the third is checked without "--design" and with "--design --allow-existing-done-new"
Then no output contains "that no GREEN or TIER-C row repeats"

Scenario: [GPR-AR-05] [Tier C - Integration] a red base with an owner does not stop the runner
Given the runner of "GPR-HP-05" in a repository whose check "test" fails until the task is done, and an HLD with "Base gate owner: python:test -> task_01"
When "LifecycleRunner.run" runs
Then stdout contains "BASE_GATE: RED python:test (owner task_01)", the implementation step runs, and the run returns 0 at the stage "awaiting_finish"

Scenario: [GPR-AR-06] [Tier C - Integration] verify-tier reports how far the base has moved and keeps the tier
Given the epic branch, first level with "main" and then with one newer commit on "main"
When "integrate_branch.py verify-tier --base main --format json" runs in each case
Then both exit 0 with the same tier; the first has "base_behind" equal to 0 and no warning; the second has "base_behind" equal to 1 and the warning "main has 1 commit(s) that epic/demo lacks; run preflight and rebase again before you verify"

Scenario: [GPR-AR-07] [Tier C - Integration] no lifecycle text sends the gate before the review to the smaller profile
Given the Markdown files of "skills/dev-lifecycle", "skills/dev-implementation", "skills/cross-model-review", "skills/sync-shared-contracts" and "skills/principal-review", with "rules/CRITICAL_RULES.md", "docs/lifecycles.en.md" and "skills/pr_review/SKILL.md"
When the test reads them, Vietnamese mirrors left out
Then none of the files before the last contains "--profile pr", "(`pr`)" or "quality_check profile pr", the three files "skills/dev-lifecycle/SKILL.md", "skills/dev-implementation/SKILL.md" and "skills/cross-model-review/SKILL.md" contain "--profile epic", and the last still contains "profile pr"

Scenario: [GPR-AR-08] [Tier C - Integration] the new suites are registered and the change log names every change
Given "scripts/verify.sh" and "CHANGELOG.md" of the repository
When the test reads the suite list and the section "Unreleased"
Then the list holds every tracked file "tests/test_gpr_*.py" once with the section "66", and the section names "base-gate", "--mark-pre-review-complete", "--finalize-pre-review", "--repeat-each", "(delete)", "base_behind", "R11" and "Base gate owner:"
```

## Fault Injection and Rejection Paths (FR)

```gherkin
Scenario: [GPR-FR-01] [Tier C - Integration] a base run that cannot judge the base stores nothing
Given a quality repository with a counting check and six cases: "D3NEXUS_HOST_LOAD_MAX" equal to "0.000001" with "D3NEXUS_HOST_LOAD_WAIT" equal to "0"; the epic branch with a changed "src/app.py"; an uncommitted change of "src/app.py" on "main"; a repository without a registry; a stored PASS with an uncommitted change of "src/app.py" and the option "--force"; and a check that itself changes "src/app.py"
When "base-gate run" runs in each case
Then each exits 0, and the check runs in the last case only; stdout starts with "BASE_GATE: UNKNOWN (not evaluated: host_busy", "BASE_GATE: UNKNOWN (nothing was run: HEAD holds code changes that main lacks)", "BASE_GATE: UNKNOWN (nothing was run: uncommitted changes in src/app.py)", "BASE_GATE: NOT_CONFIGURED (.agents/quality/check_quality.json not found)", "BASE_GATE: PASS" and "BASE_GATE: UNKNOWN (not evaluated: after the run, uncommitted changes in src/app.py)"; the fifth leaves the stored result byte-identical and prints "warning: nothing was run: uncommitted changes in src/app.py" on stderr, and the others leave no JSON file in the store

Scenario: [GPR-FR-02] [Tier C - Integration] the audit names the changed lines of an amended test
Given an epic that changes the lines 3, 4 and 8 of the old test "tests/test_old.py", once with an "(amend)" bullet and a reason in the task "task_01_demo" and once without
When "audit_epic.py --epic-dir demo --base main" runs in each case
Then the first exits 0 and prints "tests/test_old.py — amended, authorised by task_01_demo: the limits are inclusive now (base lines 3-4, 8)", and the second exits 1 and prints "tests/test_old.py — unauthorised (changed-lines)"

Scenario: [GPR-FR-03] [Tier C - Integration] the mark before the review is as strict as the final one
Given the epic branch with a passing epic run, and three cases: no proof; the proof and an uncommitted change of "src/app.py"; and the proof with a receipt of the profile "pr"
When "--mark-pre-review-complete --base-ref main" runs in each case
Then each exits 1 and names "negative_proof_missing", "dirty_working_tree: src/app.py" and "receipt_profile_not_epic", and the receipt has no key "pre_review_complete"

Scenario: [GPR-FR-04] [Tier C - Integration] a Playwright spec that is not repeated three times is refused
Given a repository with the wrapper and five tasks: a spec that imports "@playwright/test" with a GREEN row without the option; the same with "--repeat-each=2"; the same whose only "--repeat-each=3" stands in a REGRESSION row; a spec that imports "test" from "./fixtures", which imports "@playwright/test"; and a new spec beside an existing Playwright spec, run by "python3 scripts/run_web_e2e.py --cwd . --test-cmd npx --no-install playwright test"
When "check_task_contract.py --design" checks each task
Then each output contains the path of the spec and " is a Playwright spec that no GREEN or TIER-C row repeats; add --repeat-each=3 to a row that runs it"

Scenario: [GPR-FR-05] [Tier C - Integration] a red base without an owner stops the runner before the first wave
Given a runner at the stage "implementation" in a quality repository whose check "test" fails on "main", and an HLD without an owner line
When "LifecycleRunner.run" runs
Then it returns 1 with the halt reason "BASE_GATE_RED", the implementation step does not run, no verifier brief is sent, and the pending decision of the epic has the kind "blocker" and contains "python:test is red on the base and has no owner"

Scenario: [GPR-FR-06] [Tier C - Integration] a landing stays valid when its result cannot be stored
Given the epic branch with a passing epic run and the proof, once with a receipt that has no mark, and once with a complete receipt and a plain file at the path of the store
When "integrate_branch.py land --base main --verified <HEAD> --format json" runs in each case
Then both exit 0 and "main" holds the merge; "base_gate" is "base-gate: no complete receipt" in the first and starts with "warning: not stored: " in the second

Scenario: [GPR-FR-07] [Tier C - Integration] the author and the reviewer are asked the same four questions
Given the files "skills/dev-designer/references/design-grounding-checklists.md" and "skills/principal-review/references/principal-review-rules.md"
When the test reads them
Then the first names "Exact File Sets", "Old Values of a Changed Rule", "Scope of a Check" and "Comparison Experiments", and the second names "Exact File Sets & Old Rule Values", "Scope of a Check" and "Comparison Experiments"

Scenario: [GPR-FR-08] [Tier C - Integration] a failure that only the full profile sees is found before the review
Given the epic branch in a quality repository whose check "test_coverage" fails and is in the profile "epic" but not in "pr"
When a run with "--profile pr" and then an epic run execute, and "run_external_review.py run --epic-dir demo --base main" starts with a stub reviewer
Then the first exits 0, the second does not and leaves no epic receipt, and the review exits 2 without starting the reviewer

Scenario: [GPR-FR-09] [Tier C - Integration] an owner line counts only when it names a task of the epic
Given a stored red "python:test", the epic "demo" with the one task "task_01_fix", and five versions of its HLD: "Base gate owner: python:test -> task_01"; the same line with "task_09"; no owner line; "Base gate owner: python:test task_01"; and the first line inside a fenced code block
When "base-gate show --epic-dir demo" runs for each version
Then the first exits 0 and prints "BASE_GATE: RED python:test (owner task_01)"; the others exit 1 and print "python:test: owner task_09 is not a task of this epic", "python:test is red on the base and has no owner", "malformed line, expected 'Base gate owner: <provider>:<capability> -> task_NN': Base gate owner: python:test task_01" and "python:test is red on the base and has no owner"

Scenario: [GPR-FR-10] [Tier C - Integration] a (delete) bullet that names no single existing file is refused
Given a repository with "src/b.py" and four tasks with the bullets "`src/a.py` (delete) (new)", "`src/*.py` (delete)", "`src` (delete)" and "`src/gone.py` (delete)"
When "check_task_contract.py --design" checks each task
Then the outputs contain "(delete) cannot be combined with (new): src/a.py", "(delete) requires an exact path: src/*.py", "(delete) requires an exact path: src" and "(delete) path does not exist: src/gone.py"

Scenario: [GPR-FR-11] [Tier C - Integration] a gate before the review that cannot be marked starts no review
Given the runner of "GPR-HP-05" whose verifier stub does the epic run and writes no proof
When "LifecycleRunner.run" runs
Then it returns 1, only verifier briefs with "--critic-not-due" were sent, no review started, and the receipt has no key "pre_review_complete"

Scenario: [GPR-FR-12] [Tier C - Integration] a receipt is not completed without a decided review of the same code
Given the audited epic with a passing epic run, the proof and the mark of "--mark-pre-review-complete", and six cases: a commit of ".devtool/GATE_LEDGER.md" and no review; a review record with an undecided "Important" finding; a review record for the commit of "main"; a recorded review and a later commit that changes "src/app.py"; a recorded review and a receipt without the mark; and a recorded review of an epic whose task has no evidence file
When "--finalize-pre-review --epic-dir demo --base-ref main" runs in each case, and once without "--epic-dir"
Then the six calls exit 1 with the status "REBIND_INELIGIBLE" and the reasons "review_missing", "review_check_failed: exit 1", "review_missing", "non_metadata_paths_changed: src/app.py", "gate4_incomplete" and "audit_epic_failed: exit 1", and leave the receipt byte-identical; the call without "--epic-dir" exits 2 with "--finalize-pre-review needs --epic-dir" on stderr

Scenario: [GPR-FR-13] [Tier C - Integration] a command that does not run Playwright on the spec repeats nothing
Given a repository with the wrapper and a script "scripts/smoke.py" without the option "--test-cmd", a task that changes "tests/e2e/a.spec.ts", which imports "@playwright/test", and thirteen variants of its GREEN row, each with "--repeat-each=3" and, unless it says otherwise, the words "playwright test tests/e2e/a.spec.ts" at its end: behind "echo"; behind "python3 scripts/smoke.py --label"; behind "python3 scripts/smoke.py --test-cmd"; behind "python3 -c 'print(1)'"; behind "bash -c 'echo 1'"; behind "npm run"; behind "npm --userconfig"; behind "npm exec" without "--"; behind "npx -c 'echo 1'"; "npx --no-install vitest run tests/e2e/a.spec.ts"; the wrapper without "--test-cmd"; the wrapper with "playwright test tests/e2e/other.spec.ts" behind "--test-cmd"; and "npx --no-install playwright test tests/e2e/a.spec.ts --list"
When "check_task_contract.py --design" checks each variant
Then each output contains "tests/e2e/a.spec.ts is a Playwright spec that no GREEN or TIER-C row repeats; add --repeat-each=3 to a row that runs it"
```
