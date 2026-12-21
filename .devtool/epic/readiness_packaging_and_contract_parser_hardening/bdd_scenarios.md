# Readiness, Packaging, and Contract Parser Hardening — BDD Scenarios

## Table of Contents

- [Happy Path (HP)](#happy-path-hp)
- [Edge Cases and Boundary Conditions (EC)](#edge-cases-and-boundary-conditions-ec)
- [State Transitions and Multi-Step Flows (ST)](#state-transitions-and-multi-step-flows-st)
- [Architectural and Boundary Rules (AR)](#architectural-and-boundary-rules-ar)
- [Fault Injection and Rejection Paths (FR)](#fault-injection-and-rejection-paths-fr)

## Happy Path (HP)

```gherkin
Scenario: [RPCPH-HP-01] [Tier C - Integration] program_of ignores shell builtin test, Python cap matcher unwraps non-uv launchers, and live-store sentinel stays intact
Given a temporary git repository with a tracked "test/sample_test.py" file, a tracked "scripts/tool.py" file, ".agents/quality/python-quality.json" registering "uv run ruff check" and "uv run mypy --strict", a task whose Verification table runs "test -z \"$(git status --porcelain)\"" alongside "$VENV/bin/ruff check src/app.py" and "python3 -m mypy --strict src/app.py", and a pre-run snapshot of checkout ".devtool/state/" excluding "quality_active.json", ".quality_active.lock", "*.lock", "*.tmp", and ".tmp-*"
When "task_contract.program_of()" and "check_task_contract.py --design" execute on the temporary repository
Then "program_of('test -z \"$(git status --porcelain)\"', root)" returns None while "program_of('python3 scripts/tool.py', root)" returns "scripts/tool.py", "check_task_contract.py --design" exits 0 with 0 problems, and the post-run ".devtool/state/" snapshot matches the pre-run snapshot byte-for-byte

Scenario: [RPCPH-HP-02] [Tier C - Integration] package_epic transitions Queued HLD status to Packaged so R7 passes and emits promote guidance for backlog tasks
Given a temporary git repository containing a valid epic whose HLD Status is "Queued (backlog) — behind alpha_epic" and whose task files carry status "backlog"
When "package_epic.py <epic_dir>" runs followed by "check_epic_readiness.py <epic_dir>" and "resume_context.py --emit-prompt implement --epic <slug>"
Then the HLD Status is updated to "Packaged (<YYYY-MM-DD>) — queued behind alpha_epic", "check_epic_readiness.py" exits 0 with "R7 PASS", "handoff.md" contains "sync_task_status.py promote", and "--emit-prompt implement" output contains "sync_task_status.py promote"

Scenario: [RPCPH-HP-03] [Tier C - Integration] check_task_contract matches Rust --test <stem> downstream callers and passes valid cargo test RED exit 101 rows
Given a temporary Rust workspace repository containing "crates/api/Cargo.toml", "Cargo.lock", "crates/api/src/lib.rs", and "crates/api/tests/api_flow.rs" listed under Downstream Callers, and a task whose RED row runs "cargo test -p api --test api_flow" with Expect 'exit 101; contains "test result: FAILED"' and REGRESSION row runs "cargo test -p api --lib && cargo test -p api --test api_flow"
When "check_task_contract.py --design --hld <hld> --tasks <task>" executes
Then the validator exits 0 with "Result: 0 problems — PASS" and reports 0 missing downstream caller errors

Scenario: [RPCPH-HP-04] [Tier C - Integration] check_epic_readiness strips backticks from R6 roots and runs --baseline cleanly under worker env when only .devtool/ is dirty
Given a temporary git repository with a valid epic whose HLD writes "Integration test roots: `tests/integration/`" (with backticks), an uncommitted file inside ".devtool/epic/demo/notes.md", and a GREEN row echoing "$CARGO_BUILD_JOBS" expecting "exit 0"
When "check_epic_readiness.py demo --baseline" executes
Then R6 parses "tests/integration/" without backticks and reports "R6 PASS", and R8 executes the baseline row (not skipped as dirty tree) with "CARGO_BUILD_JOBS" populated from the worker environment and reports "R8 PASS"

Scenario: [RPCPH-HP-05] [Tier C - Integration] scripts/verify.sh registers all five Section 57 suites and end-to-end readiness, packaging, and dispatch --print-env succeed together
Given the repository's "scripts/verify.sh" and a temporary end-to-end epic exercising backticked R6 roots, a Queued HLD status, valid kit-script CLI flags, and "dev_config.py dispatch --print-env"
When Section "57" entries in "scripts/verify.sh" are inspected and the full readiness -> package_epic -> post-packaging readiness -> dispatch --print-env workflow runs
Then Section "57" lists all five "tests/test_rpcph_*_integration.py" files on disk, readiness and packaging both exit 0 with R7 PASS, and "dispatch --print-env" exits 0 returning valid JSON containing "CARGO_BUILD_JOBS"
```

## Edge Cases and Boundary Conditions (EC)

```gherkin
Scenario: [RPCPH-EC-01] [Tier C - Integration] command_paths skips -c/-e inline code payloads, accepts task_* evidence files, and allows same-task (new) nested directories and globs
Given a temporary git repository and a task that declares "- `packages/new_pkg` (new)" and "- `packages/new_pkg/lib/src/core.py` (new)" and "- `packages/new_pkg/**` (new) — package sources", an Evidence file ".devtool/epic/demo/evidence/task_01_proof.json (new)", and a Verification row running "python3 -c \"import sys; print('a/b/c')\"" plus a row referencing "packages/new_pkg/lib/src/core.py"
When "check_task_contract.py --design" executes
Then the validator exits 0 with 0 problems, does not treat "'a/b/c'" as a missing path, accepts "task_01_proof.json", and resolves both the nested "(new)" file and glob-matched row path

Scenario: [RPCPH-EC-02] [Tier C - Integration] dev_config.py dispatch --role exposes choices and help, and --print-env supports both json and shell formats
Given CLI invocations "dev_config.py dispatch --help", "dev_config.py dispatch-wave --help", "dev_config.py dispatch --print-env --cwd <repo>", and "dev_config.py dispatch --print-env --env-format shell --cwd <repo>"
When each command executes
Then both "--help" outputs show "{orchestrator,runner}" and "Caller governance role", "--print-env" JSON output decodes to a dict containing "CARGO_BUILD_JOBS" and "RUST_TEST_THREADS", and "--env-format shell" emits shell-escaped "export KEY=VALUE" lines

Scenario: [RPCPH-EC-03] [Tier C - Integration] check_task_contract warns on missing monorepo root lockfile, parallel lockfile collision, cross-package manifest omission, and unlisted return-shape test callers
Given a temporary monorepo with tracked root "pubspec.lock", "packages/a/pubspec.yaml", "packages/b/pubspec.yaml", and four tasks where Task 1 edits "packages/a/pubspec.yaml" without "pubspec.lock", references "packages/b/lib/port.dart" in Read-only context without depending on "b", and changes return shape of existing symbol "compute_score_matrix" referenced by unlisted "tests/test_score_caller.py", Task 2 and independent parallel Task 3 both claim "pubspec.lock" in Allowed files, and Task 4 (blocked by Task 2) also claims "pubspec.lock"
When "check_task_contract.py --design" executes across all four tasks
Then stderr emits non-blocking warnings naming "pubspec.lock" omitted in Task 1, a parallel lockfile collision between Task 2 and Task 3 (and zero collision warning between Task 2 and its dependent Task 4), "packages/a/pubspec.yaml" missing dependency on "b", and "tests/test_score_caller.py" referencing "compute_score_matrix"

Scenario: [RPCPH-EC-04] [Tier C - Integration] check_epic_readiness --baseline skips (new) glob targets cleanly and still skips dirty trees when non-.devtool files are modified
Given a temporary git repository with a task declaring "- `src/new_mod/**` (new)" and a TIER-B row referencing "src/new_mod/a.py"
When "check_epic_readiness.py demo --baseline" runs first on a clean tree and second after modifying "README.md"
Then the first run skips the row referencing "src/new_mod/a.py" without warning and reports "R8 PASS", and the second run emits "R8 WARN baseline skipped: dirty tree"

Scenario: [RPCPH-EC-05] [Tier C - Integration] Existing pinned test fixtures for Rust RED exit 101 and readiness 0 WARN remain green across the full epic contract
Given the amended Rust RED fixtures in "tests/test_phase2a_validator_parity.py" and "tests/test_v142_task_contract_and_dispatch.py" and a clean baseline epic without spec IDs or quiet-script mismatches
When "check_task_contract.py --design" and "check_epic_readiness.py" evaluate the clean epic
Then both validators exit 0 with "0 problems" and "0 FAIL, 0 WARN — PASS"
```

## State Transitions and Multi-Step Flows (ST)

```gherkin
Scenario: [RPCPH-ST-01] [Tier C - Integration] Kit-script CLI flag validator accepts valid flags across both Verification rows and Decisions Already Made prose
Given a temporary git repository and a task whose Verification row calls "check_bdd_traceability.py tests --scenarios .devtool/epic/demo/bdd_scenarios.md --roots tests/" and whose Decisions Already Made prose quotes "python3 $D3NEXUS_KIT/scripts/dev_config.py dispatch --persona programmer --mode write --role orchestrator"
When "check_task_contract.py --design" executes
Then the validator exits 0 with 0 problems after verifying every "--flag" against the scripts' AST-parsed argparse definitions

Scenario: [RPCPH-ST-02] [Tier C - Integration] package_epic --revise drops queued promote guidance once backlog tasks are promoted to todo
Given a packaged queued epic whose "handoff.md" contains the "Queued: run promote first" guidance while tasks are "backlog"
When all epic tasks are updated to status "todo" and "package_epic.py <epic_dir> --revise --reason 'Promoted to todo'" runs
Then the revised "handoff.md" records the revision entry and no longer contains the queued promote warning, and "--emit-prompt implement" omits the promote precondition step

Scenario: [RPCPH-ST-03] [Tier C - Integration] check_task_contract --design surfaces R6 Integration results coverage defects per task when --hld is provided
Given a temporary git repository whose HLD sets "Integration test roots: tests/integration/" and "Integration results: pytest tests/integration/test_a.py -> build/out.xml" and a task whose TIER-C row runs "tests/integration/test_b.py"
When "check_task_contract.py --design --hld <hld> --tasks <task>" runs
Then the validator exits 1 and reports that "tests/integration/test_b.py" is in no "Integration results" command

Scenario: [RPCPH-ST-04] [Tier C - Integration] check_epic_readiness detects untraced spec AC/REQ clauses, wave-order inversions, and quiet-script stdout expectations
Given a temporary git repository with a design spec defining "AC-01" and "AC-02", an HLD with a "## Spec Requirements" table leaving "AC-02" unmapped, Task 01 (Wave 1) whose Verification row runs "scripts/later_cli.py" created "(new)" by Task 02 (Wave 2), and Task 02 whose Verification row runs a quiet-on-success script created by Task 01 ("prints nothing on success") while expecting 'exit 0; contains "snapshot"'
When "check_epic_readiness.py demo" runs
Then readiness reports a FAIL for the unmapped "AC-02" HLD requirement row, a FAIL for the wave-order inversion referencing "scripts/later_cli.py", and a WARN for the quiet-on-success stdout mismatch

Scenario: [RPCPH-ST-05] [Tier C - Integration] Gate 1 confirmation lifecycle rejects compound fillers and succeeds on explicit approval
Given a temporary git repository running "resume_context.py --gate 1 --epic demo --approved 'Spec approved'"
When invoked first with "--confirm-text 'okay, continue'" and then with "--confirm-text 'Approve Gate 1 spec'"
Then the first invocation exits 2 with "AMBIGUOUS_GATE1_CONFIRMATION" without writing the ledger, and the second invocation exits 0 and records Gate 1 in the ledger
```

## Architectural and Boundary Rules (AR)

```gherkin
Scenario: [RPCPH-AR-01] [Tier C - Integration] task_contract.program_of never resolves a tracked directory or shell builtin as an implicit protected path
Given a temporary git repository with tracked directories "test/", "set/", and "true/" containing tracked files underneath
When "task_contract.program_of()" evaluates "test -f README.md", "[ -f README.md ]", "set -e", and "true"
Then every call returns None and "check_task_contract.py --verbose" reports "Implicit protected paths: none"

Scenario: [RPCPH-AR-02] [Tier C - Integration] dev_config.py dispatch --print-env matches agy_dispatch._isolate_launch_env identically
Given the repository root as "--cwd"
When "dev_config.py dispatch --print-env --cwd <root>" output JSON is compared against "agy_dispatch._isolate_launch_env(root, dict(os.environ))"
Then the worker-injected keys ("CARGO_BUILD_JOBS", "RUST_TEST_THREADS", "NEXTEST_TEST_THREADS", "D3NEXUS_KIT", "PAGER", "GIT_PAGER") match identically

Scenario: [RPCPH-AR-03] [Tier C - Integration] verification-rows.md documents Rust RED exit 101, Cargo --test <stem>, and valid check_bdd_traceability.py flags
Given "skills/dev-designer/references/verification-rows.md" on disk
When its Rust and Python sections are inspected
Then the Rust RED row uses 'exit 101; contains "test result: FAILED"', the document explains Cargo "--test <stem>" caller matching and per-symbol "new" prefix grammar, and every "check_bdd_traceability.py" example includes required flags

Scenario: [RPCPH-AR-04] [Tier C - Integration] check_epic_readiness.py delegates parse_integration_test_roots to task_contract with zero duplicate definition and wires --check-tracked-links in R1
Given "skills/dev-implementation/resources/scripts/check_epic_readiness.py" on disk and a temporary git repository whose spec links to an untracked local file "data/untracked.csv"
When "check_epic_readiness.py" source is inspected and executed on the temporary repository
Then "check_epic_readiness.py" does not define its own "def parse_integration_test_roots" function, and R1 exits 1 with a "check_document.py" finding flagging the untracked link target

Scenario: [RPCPH-AR-05] [Tier C - Integration] Batch 2A-1 edits remain strictly within owned modules with zero overlap against Batch 2B and Batch 2C files
Given the epic's five task contracts in ".devtool/epic/readiness_packaging_and_contract_parser_hardening/"
When all "Allowed files" entries across the five tasks are unioned
Then none of "sync_task_status.py", "bootstrap_worktree.sh", "verify_polyglot_registry.py", ".vscode/settings.json", or "quota_dashboard.html" appears in any task's Allowed files
```

## Fault Injection and Rejection Paths (FR)

```gherkin
Scenario: [RPCPH-FR-01] [Tier C - Integration] check_task_contract rejects unparseable Allowed files bullets, missing check_bdd_traceability tests flags, and invented kit-script flags in Decisions prose
Given a temporary git repository and tasks containing (a) "- `src/app.py` (new): trailing prose" under Allowed files, (b) a Verification row calling "check_bdd_traceability.py tests" without "--scenarios" or "--roots", and (c) Decisions Already Made prose calling "sync_contracts.py ack --notes 'hello'" where "--notes" does not exist
When "check_task_contract.py --design" executes on each task
Then every task fails with exit 1 naming the unparseable Allowed bullet, the missing "check_bdd_traceability.py tests" required flags, and the unknown "--notes" option on "sync_contracts.py"

Scenario: [RPCPH-FR-02] [Tier C - Integration] validate_gate1_confirmation rejects compound bare filler replies and dev_config.py dispatch rejects invalid --role values
Given compound filler inputs "okay, continue", "ok, go ahead", "yes, proceed", and "ok, tiếp tục", and CLI invocation "dev_config.py dispatch --role stage4-verifier ..."
When "resume_context.validate_gate1_confirmation()" and "dev_config.py" argparse evaluate them
Then every compound filler returns "(False, 'AMBIGUOUS_GATE1_CONFIRMATION...')" and "dev_config.py dispatch --role stage4-verifier" exits 2 citing invalid choice from "('orchestrator', 'runner')"

Scenario: [RPCPH-FR-03] [Tier C - Integration] check_task_contract --design fails cargo test and cargo nextest RED rows expecting exit 1 with accurate exit code guidance
Given a temporary Rust repository and two tasks where Task A's RED row runs "cargo test -p api --lib parse_ok" with Expect 'exit 1; contains "FAILED"' and Task B's RED row runs "cargo nextest run -p api --test api_flow" with Expect 'exit 1; contains "FAIL"'
When "check_task_contract.py --design" executes on each task
Then Task A fails with exit 1 suggesting "exit 101" and 'test result: FAILED', and Task B fails with exit 1 suggesting "exit 100" for nextest test failures (noting 101 is build failure)

Scenario: [RPCPH-FR-04] [Tier C - Integration] check_epic_readiness R6 fails when a backticked Integration test roots entry hides an uncovered TIER-C test file
Given a temporary git repository whose HLD declares "Integration test roots: `tests/integration/`" and "Integration results: pytest tests/integration/test_covered.py -> build/out.xml", and a task whose TIER-C row runs "tests/integration/test_missing.py"
When "check_epic_readiness.py demo" executes
Then readiness exits 1 with "R6 FAIL" naming "tests/integration/test_missing.py is in no Integration results command"

Scenario: [RPCPH-FR-05] [Tier C - Integration] package_epic restores prior HLD and handoff state on post-packaging R7 validation failure so a subsequent retry succeeds
Given a temporary git repository with a task epic where post-packaging R7 validation fails during "package_epic.package_epic()"
When "package_epic.package_epic()" raises RuntimeError on the failed run and is then retried after fixing the injected failure
Then the failed run restores the prior HLD content, deletes the newly written "handoff.md" (or restores prior "handoff.md" on revise), skips heartbeat/pending-decision mutation, and the subsequent retry of "package_epic.package_epic()" succeeds cleanly without hitting an existing-handoff error
```
