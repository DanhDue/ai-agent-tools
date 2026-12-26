# Gate 4 Semantic Test Integrity

Read when: you run Gate 4, dispatch the `gate4-verifier`, judge whether a test fakes production behaviour, read an `audit_epic.py` report, or write the Gate 5 prompt.

## Table of Contents

- [Semantic Test Integrity Governance (Gate 4 Rules)](#semantic-test-integrity-governance-gate-4-rules)
- [Negative-Test Proof](#negative-test-proof)
- [Existing-Test Lock](#existing-test-lock)
- [Audit and the Human-Read Flag](#audit-and-the-human-read-flag)
- [Failure Attribution and Git-History Verification](#failure-attribution-and-git-history-verification)
- [Host-Busy Results](#host-busy-results)

## Semantic Test Integrity Governance (Gate 4 Rules)

Gate 4 enforces strict semantic test integrity to prevent false-confidence passes. Registered providers and auditors reject test fakery with **`FAIL`**:
1. **No Reconstructed Logic**: Tests MUST import and invoke production code directly from Allowed files. Tests MUST NOT reconstruct production logic (such as retry loops, progress tracking, mapping transformations, or configuration defaults) locally within test helpers or mock harnesses. If a test reconstructs production logic instead of invoking production symbols, the review reports FAIL.
2. **Immutable Real Artifacts**: Tests MUST execute against genuine, immutable repository artifacts, schemas, and fixtures. Tests MUST NOT substitute synthetic artifacts or mock data that alter scenario anchors or weaken contractual invariants. If a test substitutes synthetic artifacts that alter scenario anchors, the review reports FAIL.
3. **Tier C Threshold & Fallback Fidelity**: A Tier C numeric threshold or quality gate MUST evaluate the real production component under test (never a fake/stubbed component standing in for the scored pipeline). Fail-open fallbacks must be verified against a real producer/error trigger, and every gated step listed in the HLD `## Rollout Strategy` must be explicitly owned by a concrete task or Gate 5 item.

*(Note: These are Gate 4 semantic integrity requirements evaluated by specialist providers and audits; no universal cross-language mechanical coverage claim is made.)*

## Negative-Test Proof

`d3nexus prove-tests` shows that the RED row of every done task fails once the epic's production change is removed, and binds that proof to the certified code tree. The `gate4-verifier` runs it before `audit_epic.py --require-proof`, which reads its receipt. Run it inside the candidate worktree.

```bash
d3nexus prove-tests --epic-dir <epic_dir> --base <base_ref> [--row-timeout 600] [--no-cache]
d3nexus prove-tests --command "<test command>" --base <base_ref> [--repo <path>] [--measure-out <file>]
```

Three scripts under `skills/dev-implementation/resources/scripts/` share the work:

| Script | Owns |
| :--- | :--- |
| `prove_epic_tests.py` | Proof units, control and revert runs, the status table, the receipt, the verdict line and the `prove-tests` command |
| `proof_revert.py` | The revert set, the default and Rust revert adapters and the state probe |
| `proof_workspace.py` | The proof worktree: disk budget, cache seeding and removal |

### Statuses

A proof unit is one RED row of one done task; rows with an identical command run once. A task that declares `RED: n/a` is `EXEMPT`. A row with a non-empty `Needs` cell is `UNPROVABLE` (`needs live environment`) and never runs, because reverted code could damage a shared database or live service.

Every other row runs twice with the same command in the proof worktree: a **control** run at HEAD, then a **revert** run after the revert set is restored to the merge base. All control runs finish before the revert, so the tree changes state once. The first matching rule gives the status:

| Condition | Status | Detail |
| :--- | :--- | :--- |
| Control run timed out | `BLOCKED` | `control failed: timeout after <t> s` |
| Control run ran no tests | `BLOCKED` | `control ran no tests` |
| Control exit is not 0 | `BLOCKED` | `control failed: exit <n>` |
| State probe of the row's stack failed | `BLOCKED` | `revert state invalid` |
| Revert run timed out | `BLOCKED` | `timeout after <t> s` |
| Revert run ran no tests | `UNPROVABLE` | `tests removed with the code` |
| Revert exit is 0 | `NOT_PROVEN` | `passes without the change` |
| An unsplittable file was reverted whole and the row's stack is `rust` | `UNPROVABLE` | `unsplittable inline tests reverted: <path>` |
| Otherwise | `PROVEN` | `load failure` when a test file did not load, else empty |

`PROVEN` shows that the row needs the epic's change, not that an assertion failed; an empty detail does not show it either. The revert also removes stubs. For each scenario, use the stronger of the task's RED run and this proof.

The proof is `FAIL` when any row is `NOT_PROVEN`, else `BLOCKED` when any row is `BLOCKED`, else `PASS`. `EXEMPT` and `UNPROVABLE` rows do not fail the proof; they are disclosed and raise the human-read flag. A compile failure after a passing control is a valid `PROVEN`; a missing command (exit 126 or 127) fails the control run and is never proof. The row's own `Expect` is not enforced on the revert run.

Rules that surprise:
- A control run that ran no tests is `BLOCKED`, because `cargo test` exits 0 when its filter matches nothing and a build failure in the revert state would otherwise count as proof of a test that never ran.
- A `BLOCKED` receipt is never reused: it records a missing command, a full disk, a dirty tree or a timeout, none of which the reuse keys capture.
- When an unsplittable Rust file (a `#[cfg(test)]` or `#[test]` item outside one trailing test module) was reverted whole, every failing `rust` row is `UNPROVABLE`, never `PROVEN`. The existing-test lock treats such a file as test content in full, so the remedy is to move its tests into one trailing `#[cfg(test)]` module.

### Revert Set and Proof Worktree

- **Revert set** (`proof_revert.py`): every path changed in `<merge-base>...HEAD` except test paths, `.devtool/`, `.agents/` and paths matching the stack's `proof_keep_globs` (manifests, lockfiles and toolchain pins; see [verification-row-grammar.md](../../dev-designer/references/verification-row-grammar.md#rule-9-the-amend-marker-for-pre-existing-tests)). The default adapter runs `git checkout <merge_base> -- <path>`, or removes a path that did not exist at the merge base. The Rust adapter keeps the trailing `#[cfg(test)]` module of a file, reduces an added file to its kept `mod` declarations plus its test module, re-appends `mod` wiring, and never removes a crate root. After the revert, a failing state probe (Rust: `cargo metadata --no-deps --format-version 1`) gives `BLOCKED` `revert state invalid`.
- **Proof worktree** (`proof_workspace.py`): `<primary checkout>/.worktrees/<name>-proof`, detached at the candidate's HEAD, so the candidate tree is never touched. A `BLOCK` from `check_disk_budget` gives `BLOCKED` `disk budget`. Build caches are linked from the epic worktree and the receipt records `cache_seed` as `seeded` or `cold`; a cold seed prints `warning: proof cache seed is cold`. The worktree is removed on exit, also after an exception; only the receipt remains.

### Receipt, Reuse and Output

The receipt is `build/quality/negative_proof.json`: `schema`, `status`, `mode`, `head_sha`, `code_tree_sha`, `merge_base_sha`, `rows_digest`, `cache_seed`, `cache_mounts`, `revert_set` and one entry per row.

- **Reuse**: a receipt is reused, with `cached=yes` and no worktree, when `code_tree_sha`, `merge_base_sha` and `rows_digest` all match and neither its status nor any row is `BLOCKED`. Metadata-only commits therefore keep it valid.
- **Dirty tree**: epic mode refuses a dirty candidate with `BLOCKED` and the detail `working tree not clean`; entries under `.devtool/` and `build/quality/` do not count. The check runs before the reuse check, so a dirty tree replaces a still-valid `PASS` receipt with a `BLOCKED` one, and the next clean run proves every row again.
- **Output**: one line per unit, `<task_stem> <row_id> <STATUS> <detail>`, or `<task_stem> - EXEMPT <reason>`; the last stdout line is the verdict, quoted verbatim in the `gate4-verifier` summary:

  ```text
  NEGATIVE_PROOF: status=<PASS|FAIL|BLOCKED> mode=<enforce|report|adhoc> proven=<n> not_proven=<n> unprovable=<n> blocked=<n> exempt=<n> cached=<yes|no>
  ```

- **Exit code**: 0 for `PASS` and for any status in `report` mode; 1 for `FAIL` or `BLOCKED`; 2 for a usage error, with no receipt.
- **Ad hoc mode** (`--command`): proves one command with no task contract and writes no receipt. It passes only for `PROVEN`: `UNPROVABLE` and `NOT_PROVEN` both map to `FAIL`, while epic mode lets `UNPROVABLE` pass and raises the human-read flag. `--measure-out` also writes the cost of the run and fails when the worktree was not removed.

Gate 4 certification and rebind require this receipt in `enforce` mode: [quality_check/SKILL.md](../../quality_check/SKILL.md#step-6-gate-4-certification).

## Existing-Test Lock

Pre-existing test content is a test path that exists at the merge base, or the inline tests of a `.rs` file that exists at the merge base: the trailing test module of a file that splits as `trailing`, and the whole file when it is `unsplittable`.

A change is a modification when a line of that content is deleted or changed (whitespace-only differences ignored), the file is deleted or renamed, or an added line matches the stack's `test_weakening` patterns (skip and ignore markers). Appended lines are not a modification and a new test file is not covered.

- **Authorisation**: an `(amend)` bullet on the task's `Allowed files`, written by Role 2.1 only ([grammar](../../dev-designer/references/verification-row-grammar.md#rule-9-the-amend-marker-for-pre-existing-tests)). An implementer or fixer never adds it; see [worker-execution-rules.md](worker-execution-rules.md#pre-existing-tests-stop-and-report).
- **SCOPE row** (`run_task_checks.py`): compares the working tree with `HEAD` and reports `existing test modified without (amend): <path>`. A test file tracked at the slot's `HEAD` counts as pre-existing, which covers a test written by an earlier task of the same epic.
- **Audit** (`audit_epic.py`): the authority, because it inspects the whole `<merge-base>..HEAD` range including review-fix commits, which never run a SCOPE row.
- **`report` mode**: the SCOPE violation text goes to the record's `disclosed` list and the row outcome is unchanged; see [quality_check/SKILL.md](../../quality_check/SKILL.md#verification-integrity-switch).

## Audit and the Human-Read Flag

`audit_epic.py --epic-dir <epic_dir> --base <base_ref> [--require-proof] [--review-not-due|--critic-not-due]`. Gate 4 passes `--require-proof`. Sections, in order: `Evidence`, `Legacy tasks`, `Protected paths`, `Anti-stub check`, `Existing tests`, `Negative proof`, `RED by load failure` (only when the evidence of a done task marks a row), `Grader amendments`, `Commits outside tasks`, `Gate 5 items`, `Load-bearing paths`, `Red-Team Review`.

- `Existing tests`: `<path> — amended, authorised by <task_stem>: <reason> (base lines <ranges>)`, with `(<kind>)` in place of the ranges when the change has none, or `<path> — unauthorised (<kind>)`; an unauthorised item fails the audit in `enforce` mode.
- `Negative proof`: every row that is not `PROVEN`, in the proof's line format; with `--require-proof`, `missing receipt` or `stale receipt (<key>)` fails the audit in `enforce` mode; without the flag the section reads `not run`.
- `RED by load failure`: for each task the rows with `red_kind: "load-failure"`. A test file did not load, so they are weak evidence and not equal to a failed assertion. The section changes no result and gives no reason code.
- `Evidence`: recorded RED evidence with exit 126 or 127 fails it.
- `Grader amendments`: renders `(amend)` and its reason, so a late opt-in is disclosed.
- `Load-bearing paths`: each commit path the charter calls load-bearing at the merge base or at `HEAD` (including `.agents/config/charter.json`), listed as `<short sha> <path>`, or `(merge) <path>` when changed only in a merge resolution; `charter absent` when neither side has a charter ([project-charter.md](../../dev-lifecycle/references/project-charter.md#load-bearing-paths)).
- `Red-Team Review`: the state derived from `review_results.md` (with read-only fallback to historical `critic_review.json` on archived pre-ADR-0002 epics): `not required`, `missing`, `invalid`, `stale`, `position=<position> provider=<provider> family=<family> (current)` or `not due (pre-review)` ([critic-review.md](critic-review.md)).

After the unchanged `Result:` line, the last two stdout lines are:

```text
HUMAN_READ_REQUIRED: <yes|no> reasons=<comma-separated codes|none>
EPIC_AUDIT: result=<PASS|FAIL> human_read=<yes|no>
```

The flag is `yes` when any trigger holds; each is computed, none is a judgement. Codes are always printed in this order:

| Reason code | Trigger |
| :--- | :--- |
| `existing-tests-amended` | Any pre-existing test content was modified, authorised or not |
| `protected-paths-changed` | The `Protected paths` section lists a path outside `.devtool/` |
| `unproven-production-change` | A row is `UNPROVABLE`, or an `EXEMPT` task changed a path in the receipt's `revert_set` that is not documentation (`.md`, `.mdx`, `.rst`, `.txt`, `.adoc`) |
| `out-of-scope-fix` | A commit outside task commits touched a path that no task's `Allowed files` matches |
| `integrity-report-mode` | The project runs in `report` mode and a check that would have failed was only disclosed |
| `load-bearing-path` | A commit of the epic changed a path the charter calls load-bearing at the merge base or at `HEAD` (the charter file included), or changed it only in a merge resolution (`(merge) <path>`); listed before the review reason codes; Gate 5 prints `This epic changed load-bearing paths; read these diffs line by line:` followed by the paths, and names commits made after the audit as not listed ([project-charter.md](../../dev-lifecycle/references/project-charter.md#load-bearing-paths)) |
| `review-concerns` | A production path changed and the latest current `review_results.md` round recorded `Position: concerns` or `oppose`; the `Red-Team Review` section lists its strongest objection (read-only historical `critic_review.json` fallback on archived epics emits `critic-concerns`) |
| `same-family-review` | A production path changed and the latest current `review_results.md` round ran on a same-family (or unknown-family) model rather than a cross-family provider |
| `review-missing` | A production path changed and no current `review_results.md` round covers the code tree (checking both `SHA` and minor-sweep `Post-Sweep-SHA`), or the review/charter state could not be read (read-only historical `critic_review.json` fallback emits `critic-missing` when stale or invalid) |

Neither `load-bearing-path` nor the review reason codes (or historical critic fallback codes) change `Result:`, the `EPIC_AUDIT:` result or the exit code; they only raise the flag.

`RED: n/a` alone does not raise the flag; a documentation-only task stays quiet.

The audit writes `build/quality/epic_audit.json` (`head_sha`, `code_tree_sha`, `result`, `human_read`, `reasons`). The runner's final executive report opens with the `HUMAN_READ_REQUIRED:` line from a current receipt, or with `HUMAN_READ_REQUIRED: yes reasons=audit-receipt-missing` when none is current. A receipt is current when its `code_tree_sha` equals the fingerprint at HEAD, so the runner's own ledger commit does not make it stale; the report shows the Gate 4 and proof status of another code tree as `UNKNOWN (stale receipt)`, never `PASS`, and of a missing receipt as `UNKNOWN (no receipt)`. A run with `--review-not-due` (or legacy alias `--critic-not-due`, used by the Pre-Review Gate) reports nothing about the Red-Team review: the `Red-Team Review` section reads `not due (pre-review)`, the receipt holds no review code and stays current until the code tree changes. The Gate 5 prompt therefore never quotes the `HUMAN_READ_REQUIRED:` line of such a run; it quotes the line of the Gate 4 audit, which runs without the flag. The runner's final report evaluates the review reason codes (`review-concerns`, `same-family-review`, `review-missing`, or historical `critic_review.json` fallback codes) from the review record at `HEAD` instead of from the receipt, so a missing or stale record still shows after a run with the flag or a `docs/**` commit. The Gate 5 prompt quotes the audit's own line ([dev-implementation Phase 4.1](../SKILL.md#phase-41--unified-gate-5-sign-off--stage-4-finish-choice--single-final-stop--wait)).

The review dirty check in `run_external_review.py` ignores every path under `build/quality/`, so the receipts do not block a review. It cannot skip a wholly untracked, non-ignored `build/` directory, which git lists as the single entry `?? build/`; git-ignore `build/` in the project.

## Failure Attribution and Git-History Verification

Before attributing any failing test, lint, type, coverage, or architecture check as `"unrelated"`, `"pre-existing"`, or `"flaky"`, the `gate4-verifier` or reviewer MUST gather git-history and base-commit evidence:

1. Inspect `git log --oneline <base_ref>...HEAD` and `git diff --name-only <base_ref>...HEAD`, and check any `BRANCH_HISTORY_HINT:` lines emitted by `verify_polyglot_registry.py` on `GATE_FAIL:`.
2. Provide concrete base-commit probe evidence (reproducing the identical failure on `<merge_base>` or proving zero branch edits touched the failing module, package, fixtures, or shared dependencies).
3. Never dismiss a failure as `"unrelated"`, `"pre-existing"`, or `"flaky"` without quoting both `<base_ref>...HEAD` git-history verification and base-commit probe evidence.

## Host-Busy Results

A Pre-Review Gate or Gate 4 run that ends `BLOCKED` with blocker code `host_busy` evaluated nothing: the host was overloaded when the run reached its first heavy capability. Do not edit code or tests in response and do not start a fix round.
- On `load_ratio` `host_busy`, wait until the host is idle and run the gate again; after three `host_busy` results in a row, record a pending decision and stop for Role 1.0.
- On macOS `memory_pressure` `host_busy` (reported with `[top RSS: ...]`), pressure does not decay by waiting — stop after 1 blocked run and ask Role 1.0 to free memory or approve `--host-memory-gate 4`.
- On `host_low_swap_disk` or `host_oom_guard_kill` (verified `SIGKILL` correlated with `com.d3nexus.oom-guard` or low swap disk), treat as an infrastructure `BLOCKED` result rather than a product defect and reclaim disk space (`d3nexus worktree-gc`, stale `target/debug/incremental`) before re-running.
