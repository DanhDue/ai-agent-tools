# Verification Integrity Design

- **Date**: 2026-12-13
- **PIC**: khangatuaon248
- **Status**: Approved at Gate 1 on 2026-12-13 (ledger commit `14d6f8f4`)
- **Epic slug**: `verification_integrity`
- **Sequence**: Epic 1 of 3 adopting Factory practices (Epic 2: design-time risk prompts; Epic 3: project charter and back-pressure)
- **Source**: Factory reference repository (`prove-test.sh`, `factory-verifier`, `CHARTER.md`) cross-checked against kit release 1.44.1

## Table of Contents

- [Background and Problem](#background-and-problem)
- [Goals](#goals)
- [Non-Goals](#non-goals)
- [Design Overview](#design-overview)
- [Negative-Test Proof](#negative-test-proof)
- [Existing-Test Lock](#existing-test-lock)
- [Human Read Required Flag](#human-read-required-flag)
- [Fail-Closed Fixes and Verdict Lines](#fail-closed-fixes-and-verdict-lines)
- [Rollout and Compatibility](#rollout-and-compatibility)
- [Components and Files Touched](#components-and-files-touched)
- [Error Handling](#error-handling)
- [Testing Strategy](#testing-strategy)
- [Assumptions, Risks and Dependencies](#assumptions-risks-and-dependencies)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Acceptance Criteria](#acceptance-criteria)

## Background and Problem

Gate 4 certifies an epic branch by machine. Four facts about release 1.44.1 mean a green Gate 4 can
still rest on tests that prove nothing.

1. **Nothing re-proves a test after implementation.** `run_task_checks.py red` runs once, before the
   production change. Review-fix commits never get a RED run. No step after implementation, a fix
   round or a rebase checks that the new tests fail when the production change is absent.
2. **Edits to pre-existing tests are not inspected.** `TEST_ASSERTION_WEAKENED` in
   `manage_worker_pool.py` runs only from `triage-fix`, only on the Fix Pass 1 delta, only in
   interactive mode. `lifecycle_runner.py` never calls it. It counts net assertions, so replacing an
   assertion with a weaker one passes. `audit_epic.py` does not look at diffs to pre-existing tests.
3. **A RED row can pass because its command is missing.** `validate_pytest_red` returns `None` for
   every non-pytest command. A row with `Expect: exit non-zero` passes on exit 127.
4. **Gate 5 does not tell the human what to read.** The Phase 4.1 report lists audit disclosures but
   never states whether a line-by-line read is needed. The runner's final report hard-codes
   `Gate 4 Status: PASS (Candidate certified)` and prints a Top 3 list with no total.

## Goals

- Prove at Gate 4, deterministically, that each task's RED rows fail when the epic's production
  change is absent, and tell a genuine failure apart from an environment failure.
- Run that proof without a cold build and without leaving build artefacts behind, Rust included.
- Refuse changes to pre-existing tests unless the task contract opted in, with an opt-in that costs
  one annotation.
- Give Role 1.0 one line at Gate 5 that says whether a full read is required and why.
- Close the fail-open paths listed above.

## Non-Goals

- Repository-level `tier` or `load_bearing_paths` configuration. That is Epic 3; this epic uses the
  per-epic `Protected paths:` line that already exists.
- An adversarial critic lens, least-confident-decision prompts, oracle rules. That is Epic 2.
- Mutation testing. The proof removes the whole production change; it does not mutate lines.
- Per-task revert granularity. The proof uses one epic-wide revert state (see
  [Assumptions, Risks and Dependencies](#assumptions-risks-and-dependencies)).
- Changing `triage-fix`, the review caps, the heavy-slot count, or `replay_task_text.py`.
- Blocking hooks for merge or push, GitHub Issues integration, remote claim branches.
- Inline-test handling for stacks other than Rust.

## Design Overview

Three mechanisms feed one flag. The proof and the lock are deterministic scripts; the flag is
computed from their output and from audit sections that already exist.

```mermaid
flowchart TD
    A["Role 2.3 gate4-verifier starts on a clean candidate SHA"] --> B["prove_epic_tests.py"]
    B --> C{"Receipt for this code tree exists?"}
    C -->|"yes"| F["Reuse negative_proof.json"]
    C -->|"no"| D["Create the proof worktree under .worktrees and link caches"]
    D --> E["Control runs at HEAD, then one revert, then revert runs"]
    E --> F
    F --> G["audit_epic.py: Evidence, Existing tests, Negative proof"]
    G --> H["BDD traceability and quality_check --profile epic"]
    H --> I{"All PASS in enforce mode?"}
    I -->|"no"| J["Gate 4 FAIL or BLOCKED: route back to Stage 3"]
    I -->|"yes"| K["--mark-gate4-complete checks the proof receipt binding"]
    K --> L["Gate 5 report opens with HUMAN_READ_REQUIRED"]
```

The Pre-Review Gate (`--profile pr`) runs the same proof, so a vacuous test is caught before external
review spends quota. The receipt is keyed by the code tree, so Gate 4 reuses it when the review
converged without code changes.

## Negative-Test Proof

A new script, `prove_epic_tests.py` (`d3nexus prove-tests --epic-dir <epic_dir> --base <base_ref>`),
owns the proof. It reads task contracts and evidence, never edits them, and never modifies the
candidate worktree.

### Proof Units

A proof unit is one RED row of one done task. Rows with an identical command are run once and the
result is shared.

| Condition, checked before running | Row status |
|---|---|
| Task declares `RED: n/a — <reason>` | `EXEMPT` |
| Row has a non-empty `Needs` cell | `UNPROVABLE (needs live environment)` — never run |
| Otherwise | run control and revert |

Rows with `Needs` are never run in the revert state. Reverted code running against a shared database
or a live service can damage state that other epics use.

### Control and Revert Runs

Every remaining row runs twice in the proof worktree. The control run answers the question "is a
failure here caused by the missing change or by this environment".

1. **Control.** At HEAD, unmodified, the row's command must exit 0.
2. **Revert.** After the revert set is restored to the merge base, the same command runs again.

| Control | Revert run | Row status | Why |
|---|---|---|---|
| non-zero exit or timeout | not run | `BLOCKED (control failed: <detail>)` | The environment or the row is broken; nothing can be concluded |
| exit 0 | timeout | `BLOCKED (timeout)` | Inconclusive |
| exit 0 | runner reports no tests ran, any exit code | `UNPROVABLE (tests removed with the code)` | The test does not exist without the change, so it neither failed nor passed |
| exit 0 | exit 0, tests ran | `NOT_PROVEN` | The test passes without the change |
| exit 0 | any other non-zero exit | `PROVEN` | Only the production change differs between the two runs |

Consequences of this table:

- **A compile failure is a valid proof.** When a test calls a symbol the revert removed, the build
  fails after a passing control, so the row is `PROVEN`. This matches the documented rule that a
  compile error satisfies RED in compiled languages.
- **A missing command is never a proof.** Exit 127 from a missing binary, a missing dependency or an
  unbootstrapped worktree fails the control run and yields `BLOCKED`.
- **The row's own `Expect` is not re-enforced on the revert run.** A RED row written against a stub
  (`exit 1; contains "FAILED"`) may fail with an import error once the stub is gone. The receipt
  records `matches_red_expect: true|false` for information only.
- **Order of runs.** All control runs happen first, then the revert is applied once, then all revert
  runs. The tree changes state exactly once.

Aggregate status follows the kit convention `FAIL > BLOCKED > PASS`: `FAIL` when any row is
`NOT_PROVEN`; otherwise `BLOCKED` when any row is `BLOCKED`; otherwise `PASS`. `EXEMPT` and
`UNPROVABLE` rows do not fail the proof; they are disclosed and raise the human-read flag.

A design-time rule supports the control run: `check_task_contract.py --design` reports a problem when
a RED row has no GREEN row with the same command in the same task. The canonical tables in
`verification-rows.md` already follow this shape.

### Revert Set

The revert set is every path changed in `<merge-base>...HEAD` except the paths below, which stay at
HEAD.

| Kept at HEAD | Reason |
|---|---|
| Test paths (`TriageSurfaceRegistry.is_test_file` plus the stack's `test_routing` globs) | They are the tests under proof |
| `.devtool/**`, `.agents/**` | Lifecycle state and kit configuration |
| Dependency manifests, lockfiles and toolchain pins, per stack | See below |

Manifests and lockfiles stay at HEAD for two reasons. A new test dependency declared by the epic
would otherwise break the test build for a reason unrelated to behaviour and produce a false
`PROVEN`. And keeping the dependency graph identical means third-party crates and packages are never
rebuilt in the revert state.

The keep-list is a new per-stack field in `_stack_lifecycle_registry.py`
(`proof_keep_globs`), overridable in `.agents/quality/<stack>-quality.json`. Starting values:

| Stack | Kept manifests and pins |
|---|---|
| rust | `Cargo.toml`, `Cargo.lock`, `rust-toolchain*`, `.cargo/config.toml` |
| python | `pyproject.toml`, `uv.lock`, `poetry.lock`, `requirements*.txt` |
| web | `package.json`, `pnpm-lock.yaml`, `package-lock.json`, `yarn.lock`, `tsconfig*.json` |
| flutter | `pubspec.yaml`, `pubspec.lock`, `analysis_options.yaml` |
| android | `*.gradle`, `*.gradle.kts`, `gradle.properties`, `gradle/**` |
| ios | `Package.swift`, `Package.resolved`, `Podfile`, `Podfile.lock`, `*.xcodeproj/**` |

Everything else non-test is reverted: source, SQL, configuration, templates, prose. Each path is
restored with `git checkout <merge-base> -- <path>` when it existed at the merge base and removed
otherwise. No patch is applied in reverse, so there is no patch-application failure mode.

### Stack Adapters and Rust Inline Tests

The canonical Rust RED row is `cargo test -p <crate> --lib <filter>`, which targets tests written
inline in `src/` under `#[cfg(test)]`. Reverting such a file whole removes the test with the code;
cargo then runs zero tests and exits 0. A per-stack revert adapter handles this. The default adapter
reverts whole files. The Rust adapter changes how `.rs` files in the revert set are restored:

- **Modified file with a trailing test module.** The restored content is the merge-base content with
  its own trailing `#[cfg(test)]` module removed, followed by the HEAD trailing test module.
- **Added file.** The restored content is the file's `mod` declarations for children that are kept,
  followed by its trailing test module. The file is removed when both are empty, except a crate root
  (`src/lib.rs`, `src/main.rs`), which is kept so the workspace still loads.
- **Module wiring.** A `mod <name>;` line that HEAD added to a reverted file is re-appended when the
  module file it names is kept.
- **Unsplittable file.** A file with `#[cfg(test)]` or `#[test]` items outside one trailing module
  is reverted whole. Its tests then report as `UNPROVABLE`, never as `PROVEN`.

After the revert, an adapter may run a cheap state probe (Rust: `cargo metadata --no-deps`). When the
probe fails, the revert broke workspace configuration rather than removed behaviour, and every row
of that stack is `BLOCKED (revert state invalid)`.

"No tests ran" is detected by per-stack markers held in the registry next to the existing pytest
markers (`FORBIDDEN_MARKERS`). The marker strings for cargo, nextest, flutter, vitest, gradle and
swift must be captured from live runner output during Stage 2, not written from memory.

### Proof Workspace and Build Caches

The proof never runs in the candidate worktree and never uses the system temp directory.

- **Location.** `<primary>/.worktrees/<epic_dir>-proof`, detached at HEAD. It sits on the same
  filesystem device as the epic worktree, and under the directory that the ghost sweep,
  `worktree-gc`, the disk budget and the DerivedData reaper already scan.
- **Cache seeding.** `link_shared_caches(epic_worktree, proof_worktree)` — the function that seeds
  pool slots. It CoW-clones `target/`, `.venv`, `.gradle` and `.dart_tool`, symlinks `node_modules`
  and `Pods`, mirrors source mtimes so Cargo does not mark workspace crates stale, prunes duplicate
  Rust test binaries and seeds codegen outputs. The epic worktree's caches are warm from task
  verification and the Pre-Review Gate.
- **Disk.** A CoW clone costs no space until blocks diverge. The proof writes only what two
  incremental builds change. `check_disk_budget` runs first; a `BLOCK` result makes the proof
  `BLOCKED (disk budget)` instead of creating the worktree.
- **Build count.** At most two build states per run: HEAD, where the clone is already current, and
  one revert state. Rows keep their own package scope (`-p <crate>`); the proof never widens a
  command to the workspace. Kept manifests mean registry crates are not recompiled.
- **Execution.** Rows run through `run_task_checks.run_command`, so `kit_env`, the heavy-slot
  semaphore, job limits and timeouts apply unchanged. Default row timeout: 600 seconds.
- **Removal.** `git worktree remove --force` and `git worktree prune` in a `finally` block. A stale
  `-proof` directory found at start is removed first. Nothing persists after the run except the
  receipt.

The alternative of reverting in place inside the epic worktree, as Factory's `prove-test.sh` does,
was rejected: it mutates the candidate tree that Gate 4 is certifying, a crash leaves that tree
dirty, and restored files get new mtimes that force another rebuild in the following quality run.

### Receipt and Gate 4 Binding

The proof writes `build/quality/negative_proof.json`, next to `gate4_receipt.json`.

```json
{
  "schema": 1,
  "status": "PASS",
  "mode": "enforce",
  "code_tree_sha": "<compute_code_tree_fingerprint at HEAD>",
  "merge_base_sha": "<sha>",
  "rows_digest": "<sha256 of task ids, row ids and commands>",
  "cache_seed": "cow",
  "rows": [
    {
      "task": "task_03_discount_guard",
      "row": "V1",
      "command": "cargo test -p cart --lib discount_guard",
      "status": "PROVEN",
      "control_exit": 0,
      "revert_exit": 101,
      "matches_red_expect": true,
      "control_seconds": 4.1,
      "revert_seconds": 38.7,
      "output_tail": ["..."]
    }
  ]
}
```

- A receipt is reused when `code_tree_sha`, `merge_base_sha` and `rows_digest` all match. Metadata
  commits therefore do not invalidate it, which keeps the Code-Tree Equivalence Fast-Path intact.
- `mark_gate4_complete_on_receipt` gains one check: a proof receipt bound to the same code tree with
  status `PASS`. In `report` mode any status is accepted.
- `audit_epic.py` gains a `Negative proof` section that reads the receipt and lists every row that is
  not `PROVEN`. A missing or stale receipt is reported there and fails the audit when the new
  `--require-proof` flag is set, which the Gate 4 audit uses.

## Existing-Test Lock

### Definition

Pre-existing test content is a test path that exists at the merge base, or, for a stack with an
inline-test adapter, the inline test region of a source file that exists at the merge base.

A change counts as a modification when any of these holds:

- a line of pre-existing test content is deleted or changed, whitespace-only differences ignored;
- the file is deleted or renamed;
- an added line matches the stack's `test_weakening` patterns (skip and ignore markers).

Appending new lines to a pre-existing test file is not a modification. Adding a new test file is not
covered at all.

### Opt-In

A task that must change a pre-existing test says so on the `Allowed files` bullet for that file:

```markdown
Allowed files:
- `src/session/verify.py`
- `tests/unit/test_verify.py` (amend) — BDD-AUTH-12 changes the expired-token status from 500 to 401
```

- One marker, `(amend)`, and a mandatory reason after the dash. No new section, no frontmatter key.
- `ALLOWED_BULLET` already accepts a trailing `— <text>` annotation; it gains `(amend)` as a token.
  `AllowedPath` gains `amend: bool`.
- `check_task_contract.py --design` rejects `(amend)` on a path that does not exist, on a path that
  is neither a test path nor a file with inline tests, without a reason, or together with `(new)`.
- The `Files` section is already inside the tamper lock (`core_sections`), so an implementer cannot
  grant itself the marker. Role 2.1 writes it at design time and Role 1.0 sees it in the Gate 2 task
  list.

### Enforcement Points

One shared function in `task_contract.py` decides whether a diff modifies pre-existing test content.
Two callers use it.

| Where | Diff inspected | Effect |
|---|---|---|
| `run_task_checks.py verify`, SCOPE row | The task's changed paths | Violation `existing test modified without (amend): <path>`; the implementer sees it at once |
| `audit_epic.py`, new `Existing tests` section | `<merge-base>..HEAD`, all commits | Lists every modified pre-existing test as `amended — authorised by <task> (<reason>)` or `— unauthorised`; unauthorised fails the audit |

The audit is the authority because it also sees review-fix commits, which never run a SCOPE row.

### Amendments After Gate 2

When an implementer or fixer discovers that a pre-existing test must change, it stops and reports the
need. Role 2.1, the only role allowed to edit a task contract, adds the `(amend)` bullet through the
existing fix-planner or epic-update path. `grader_text` in `audit_epic.py` is extended to render the
marker, so the existing `Grader amendments` section discloses the late opt-in automatically.

## Human Read Required Flag

`audit_epic.py` ends its report with one machine line and the reasons behind it:

```text
HUMAN_READ_REQUIRED: yes reasons=existing-tests-amended,unprovable-rows
```

The flag is `yes` when any trigger below holds. Every trigger is computed, none is a judgement.

| Reason code | Trigger |
|---|---|
| `existing-tests-amended` | Any pre-existing test content was modified, authorised or not |
| `protected-paths-changed` | The `Protected paths` section lists a path outside `.devtool/` |
| `unproven-production-change` | A row is `UNPROVABLE`, or an `EXEMPT` task changed a path in the revert set |
| `out-of-scope-fix` | A commit outside task commits touched a path that no task's `Allowed files` matches |
| `integrity-report-mode` | The project runs in `report` mode and a check that would have failed was only disclosed |

`RED: n/a` alone does not raise the flag; a documentation-only task stays quiet. Epic 3 adds
`load-bearing-path` and Epic 2 adds `critic-concerns` to the same list.

Consumers:

- **Phase 4.1 of `dev-implementation`.** The Gate 5 prompt opens with the line, quoted verbatim, and
  the reason list in plain words.
- **`render_final_executive_report` in `lifecycle_runner.py`.** It prints the same line first.

## Fail-Closed Fixes and Verdict Lines

Small changes that close the remaining holes.

- **RED exit 126 and 127.** `run_row` marks a RED row `FAIL` with reason `command could not run` on
  exit 126 or 127, for every stack. `audit_epic.py` re-checks recorded RED evidence the same way.
- **One verdict line per script.** Each script prints a final machine-readable line in addition to
  its existing `Result:` line, and the role briefs require quoting it verbatim.

  ```text
  TASK_CHECKS: mode=verify result=FAIL passed=4 failed=1 blocked=0 failing=V3
  NEGATIVE_PROOF: status=PASS proven=7 not_proven=0 unprovable=1 blocked=0 exempt=2 cached=no
  EPIC_AUDIT: result=PASS human_read=yes
  ```

- **Runner report reads the receipt.** `render_final_executive_report` takes the Gate 4 status from
  `gate4_receipt.json` and the proof status from `negative_proof.json` instead of a constant string.
- **Disclosed truncation.** Both Top 3 renderers (`run_external_review.py`, `lifecycle_runner.py`)
  print `showing 3 of N` when more findings exist.
- **Cold-diff briefs.** The `task-reviewer` and `gate4-verifier` contracts in
  `scripts/resume_context.py` state that any narrative of what was implemented is to be ignored and
  that `deviations_from_task` is a claim to verify. `orchestration-roles.md` states that an
  interactive Orchestrator builds these briefs with `--emit-prompt brief` and appends no implementer
  prose. The runner already passes only `deviations_from_task`; this closes the interactive path.

## Rollout and Compatibility

The kit updates on every machine at once, so in-flight epics meet the new checks immediately. One
project-level switch covers that:

```json
{ "verification_integrity": "report" }
```

- Key `verification_integrity` in `.agents/quality/check_quality.json`, values `enforce` and
  `report`, default `enforce` when absent. The schema has `additionalProperties: false`, so
  `check-quality.schema.json` gains the key.
- In `report` mode the proof and the lock run and disclose, never fail Gate 4, and force
  `HUMAN_READ_REQUIRED: yes` with `integrity-report-mode` whenever something would have failed.
- Legacy tasks with no `## Verification` section are skipped by the proof exactly as the audit skips
  them today.
- Receipts, evidence files and task grammar stay backward compatible: `(amend)` is additive, and the
  existing `Result:` lines are unchanged.

## Components and Files Touched

| Area | File | Change |
|---|---|---|
| Proof | `skills/dev-implementation/resources/scripts/prove_epic_tests.py` (new) | Units, control and revert runs, receipt |
| Proof | `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py` | `proof_keep_globs`, no-tests markers, revert adapters, Rust adapter |
| Proof | `skills/quality_check/resources/scripts/verify_polyglot_registry.py` | Proof binding in `mark_gate4_complete_on_receipt`; read `verification_integrity` |
| Proof | `skills/quality_check/resources/schemas/check-quality.schema.json` | New key |
| Lock | `skills/dev-implementation/resources/scripts/task_contract.py` | `(amend)` grammar, `AllowedPath.amend`, shared modification check |
| Lock | `skills/dev-implementation/resources/scripts/check_task_contract.py` | `(amend)` validation; RED and GREEN same-command rule |
| Lock, fixes | `skills/dev-implementation/resources/scripts/run_task_checks.py` | SCOPE violation, RED 126/127, verdict line |
| Audit, flag | `skills/dev-implementation/resources/scripts/audit_epic.py` | `Existing tests`, `Negative proof`, flag, verdict line, `--require-proof` |
| Runner | `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` | Gate 4 verifier steps, final report, Top 3 total |
| Review | `skills/dev-implementation/resources/scripts/run_external_review.py` | Top 3 total |
| Briefs | `scripts/resume_context.py` | Cold-diff lines, verdict-line quoting |
| CLI | `bin/d3nexus` | `prove-tests` subcommand |
| Prose | `dev-implementation/SKILL.md`, `dev-lifecycle/SKILL.md`, `orchestration-roles.md`, `gate4-semantic-integrity.md`, `dev-designer/SKILL.md`, `verification-rows.md`, `verification-row-grammar.md`, `task-template-examples.md` | Gate 4 criteria, Phase 4.1, `(amend)`, proof rules; detail goes in references, not `SKILL.md` |
| Release | `scripts/verify.sh`, `CHANGELOG.md` | New suites in `SUITES`; release note |

## Error Handling

| Failure | Behaviour |
|---|---|
| Unknown base or unknown epic | Usage error, exit 2, no receipt written |
| No done task has a RED row | Receipt `PASS` with zero proven rows; exempt tasks are still listed |
| Candidate worktree dirty | Proof refuses with `BLOCKED (working tree not clean)` |
| Disk budget `BLOCK` | `BLOCKED (disk budget)`; no worktree is created |
| Cache seed fell back to a plain copy or was skipped | Proof continues; receipt records `cache_seed: cold` and the script warns on stderr |
| Proof worktree left by a crashed run | Removed at the next start; also covered by the ghost sweep |
| Row timeout | Process group killed, row `BLOCKED (timeout)` |
| Revert state probe fails | Rows of that stack `BLOCKED (revert state invalid)` |
| Receipt unreadable or bound to another code tree | Treated as absent; the proof runs again |

A `BLOCKED` proof never certifies Gate 4 in `enforce` mode, consistent with the rule that `BLOCKED`
cannot approve.

## Testing Strategy

- **Unit tests on disposable git repositories**, following the existing pattern of putting the
  scripts directory on `sys.path`. Each row status in the decision table gets a fixture: a real
  test, a vacuous test, a test removed with the code, a command that is missing, a row with `Needs`.
- **Rust adapter as a pure text transformation.** The splice rules are tested on strings, with no
  toolchain. One end-to-end test on a small cargo workspace runs only when `cargo` is present.
- **Lock tests.** Append-only edit passes; changed assertion, deleted file, rename and added skip
  marker fail; `(amend)` authorises; a late `(amend)` appears under `Grader amendments`.
- **Flag tests.** One fixture per reason code, plus a clean epic that yields `no`.
- **Regression.** Existing suites for `run_task_checks`, `audit_epic`, `check_task_contract` and the
  Gate 4 receipt stay green; evidence written by 1.44.1 still audits.
- **Measurement on a real Rust repository.** Before `enforce` becomes the default there, one MEASURE
  task records control and revert seconds and the size of the proof worktree's `target/`. No
  performance threshold is set in this spec because none has been measured.
- New test files are added to `SUITES` in `scripts/verify.sh`; new supporting files are referenced
  from a skill so section 8 of `verify.sh` passes.

## Assumptions, Risks and Dependencies

Assumptions not verified in this session:

- A CoW-cloned `target/` at a new worktree path stays warm for registry crates after
  `mirror_source_mtimes`. Pool slots rely on this today; it was not measured for the proof.
- `build/` is gitignored in every consuming project, as `gate4_receipt.json` already requires.

The three decisions least certain to be right. Role 1.0 confirmed all three as written at Gate 1;
they are settled and Stage 2 does not reopen them:

1. **Append-only edits to a pre-existing test file are free.** The stricter rule, that any change to
   such a file needs `(amend)`, closes one loophole this design leaves open: inserting an early
   `return` into an existing test is a pure addition. The looser rule was chosen because tasks
   routinely add cases to existing test files, and an opt-in demanded on most tasks stops meaning
   anything.
2. **One epic-wide revert state.** It bounds the cost at two build states, but in compiled stacks a
   build failure proves that a test references new code, not that it checks behaviour. A vacuous
   test sharing a test binary with a real one is reported `PROVEN`. Per-task revert narrows this at
   the price of one build state per task.
3. **`UNPROVABLE` does not block Gate 4.** It raises the human-read flag instead. If agents start
   co-locating tests to avoid the proof, the flag will be `yes` on most Rust epics and lose value;
   the Rust adapter is the mitigation, and its heuristics are the least tested part of the design.

Other risks:

- A flaky control run blocks Gate 4 until rerun. A flaky revert run can only produce a false
  `PROVEN`, which is the harmless direction.
- The keep-list is configuration that can hide a change from the proof. It lives under
  `.agents/quality/**`, which is a protected path by default.

Dependencies: none on other epics. Epic 3 will add `load_bearing_paths` as a further trigger for the
flag; this spec does not need it.

## Shared Contract Warnings

No `shared-contracts/` directory or symlink exists in `ai-agent-tools`. No contract check was run and
no contract decision is pending.

## Acceptance Criteria

- `d3nexus prove-tests` on a fixture with a vacuous test exits 1 and names the row `NOT_PROVEN`.
- The same command on a fixture whose command is missing reports `BLOCKED`, never `PROVEN`.
- A Rust fixture with an inline test in a modified file is `PROVEN`; one with an unsplittable layout
  is `UNPROVABLE`.
- After any proof run, `git worktree list` shows no `-proof` worktree and the candidate worktree is
  unchanged (`git status --porcelain` empty, same HEAD).
- `--mark-gate4-complete` refuses when the proof receipt is missing, stale, `FAIL` or `BLOCKED` in
  `enforce` mode.
- A changed assertion in a pre-existing test fails the SCOPE row and the audit without `(amend)` and
  passes both with it.
- `audit_epic.py` prints exactly one `HUMAN_READ_REQUIRED:` line, and the Gate 5 report opens with it.
- A RED row whose command exits 127 is recorded as `FAIL`.
- `bash scripts/verify.sh` passes.
