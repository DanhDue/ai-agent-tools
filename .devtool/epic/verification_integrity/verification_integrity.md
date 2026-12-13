# Verification Integrity High-Level Design

## Table of Contents

- [Meta Data](#meta-data)
- [Background](#background)
- [Goals and Non-Goals](#goals-and-non-goals)
- [Architecture and Technical Design](#architecture-and-technical-design)
- [Feature Maintenance Map](#feature-maintenance-map)
- [Module Contracts and Interfaces](#module-contracts-and-interfaces)
- [Impact Analysis](#impact-analysis)
- [Shared Contract Impact](#shared-contract-impact)
- [Integration Test Plan and Boundary Matrix](#integration-test-plan-and-boundary-matrix)
- [Verification Environment](#verification-environment)
- [Comprehensive BDD Scenario Coverage](#comprehensive-bdd-scenario-coverage)
- [Rollout Strategy and Mitigation](#rollout-strategy-and-mitigation)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)
- [Spec Errata](#spec-errata)

## Meta Data

- **Epic name**: `verification_integrity`
- **Status**: Planned (task breakdown confirmed; awaiting principal review)
- **PIC**: `khangatuaon248`
- **Target release**: Next `d3nexus` plugin release (`v1.45.0`)
- **Platform**: Python 3.9+ stdlib CLI and Bash (`ai-agent-tools`)
- **Depends on epic**: none
- **Source Spec**: [Verification Integrity Design](2026-12-13-verification-integrity-design.md)

## Background

A review of the Factory reference kit against `/dev-lifecycle` found four places where the lifecycle
accepts a claim instead of checking it. Each was confirmed in source before this design was written.

1. **No test is ever shown to fail without its code.** A RED row is run once, before the
   implementation, and its recorded outcome is trusted afterwards. Nothing re-runs the test against
   the tree without the production change, so a test that would pass anyway is counted as proof.
2. **Existing tests can be weakened.** The only guard is a net count of assertion lines in
   `manage_worker_pool.py` (`TEST_ASSERTION_WEAKENED`), which runs during pool triage. Replacing one
   assertion with a weaker one leaves the count unchanged, and review-fix commits are never triaged.
3. **Some failures pass silently.** `validate_pytest_red` returns `None` for every non-pytest
   command, so a Rust, Dart or Swift RED row "fails as expected" on exit 127 when the binary is
   missing. `render_final_executive_report` prints `Gate 4 Status: PASS (Candidate certified)` from a
   string constant. Both Top 3 renderers cut the list at three without saying how many were dropped.
4. **The human approver gets no signal about what needs reading.** Gate 5 presents every epic the
   same way, whether or not it changed old tests, touched protected paths or left code unproven.

## Goals and Non-Goals

### Goals

- Prove, at Gate 4, that every RED row of every done task fails when the epic's production change
  is removed, and bind that proof to the certified code tree.
- Tell a valid failure (assertion or build failure after a passing control run) apart from an
  environment failure (missing command, timeout, broken workspace), and never count the second kind
  as proof.
- Keep the proof cheap on large Rust repositories: no cold build, no second `target/`, nothing left
  on disk afterwards.
- Lock pre-existing tests against modification, with a one-token opt-in on the task's
  `Allowed files` bullet.
- End every audit with one computed `HUMAN_READ_REQUIRED:` line and open the Gate 5 report with it.
- Close the fail-open paths listed in the background, and give each script one machine-readable
  verdict line.

### Non-Goals

- Per-task revert states, mutation testing, or any coverage metric.
- Changing how RED rows are executed before implementation, beyond the exit 126 and 127 rule.
- `load-bearing-path` and `critic-concerns` reason codes. They belong to the two follow-up epics.
- "No tests ran" rules for runners that could not be captured on the authoring host (see
  [SE-08](#spec-errata)).
- Editing `.agents/quality/**` in this repository.

## Architecture and Technical Design

```mermaid
flowchart TD
    Tasks["Done task mirrors and committed evidence"] --> Units["prove_epic_tests.py: collect proof units"]
    Units -->|"RED: n/a"| Exempt["EXEMPT"]
    Units -->|"row has Needs"| NeedsRow["UNPROVABLE (needs live environment)"]
    Units -->|"runnable rows"| Workspace["proof_workspace.py: detached worktree under .worktrees, caches linked from the epic worktree"]
    Workspace --> Control["Control run at HEAD"]
    Control -->|"non-zero exit or timeout"| Blocked["BLOCKED"]
    Control -->|"exit 0"| Revert["proof_revert.py: restore the revert set to the merge base once"]
    Revert --> Probe{"State probe passes?"}
    Probe -->|"no"| Blocked
    Probe -->|"yes"| Rerun["Revert run of the same command"]
    Rerun -->|"no tests ran"| Removed["UNPROVABLE (tests removed with the code)"]
    Rerun -->|"exit 0"| NotProven["NOT_PROVEN"]
    Rerun -->|"other non-zero exit"| Proven["PROVEN"]
    Rerun -->|"timeout"| Blocked
    Exempt --> Receipt["build/quality/negative_proof.json"]
    NeedsRow --> Receipt
    Blocked --> Receipt
    Removed --> Receipt
    NotProven --> Receipt
    Proven --> Receipt
    Receipt --> Audit["audit_epic.py --require-proof: Existing tests, Negative proof, HUMAN_READ_REQUIRED"]
    Lock["task_contract.existing_test_modifications"] --> Audit
    Lock --> Scope["run_task_checks.py SCOPE row"]
    Audit --> AuditReceipt["build/quality/epic_audit.json"]
    Receipt --> Certify["verify_polyglot_registry.mark_gate4_complete_on_receipt"]
    AuditReceipt --> Report["Gate 5 prompt and final executive report"]
    Certify --> Report
```

The proof runs in its own worktree, never in the candidate. Every runnable row is executed twice
with the same command: once at HEAD (control) and once after the revert set has been restored to the
merge base. Only the production change differs between the two runs, so the pair of exit codes
classifies the row. All control runs finish before the tree is reverted; the tree changes state
exactly once.

The existing-test lock is one function with two callers. The SCOPE row gives the implementer an
immediate failure. The audit is the authority, because it inspects the whole epic range including
review-fix commits, which never run a SCOPE row.

## Feature Maintenance Map

| Capability | Canonical Entry Point | Paired Verification Suite |
| :--- | :--- | :--- |
| Runner "no tests ran" rules, per-stack `proof_keep_globs`, Rust inline-test splitter | [_stack_lifecycle_registry.py](../../../skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py) | `tests/test_vint_registry_signals.py`, `tests/test_vint_runner_fixtures.py` |
| `(amend)` grammar, existing-test modification detector, integrity mode reader | [task_contract.py](../../../skills/dev-implementation/resources/scripts/task_contract.py), [check_task_contract.py](../../../skills/dev-implementation/resources/scripts/check_task_contract.py) | `tests/test_vint_amend_and_test_lock.py` |
| SCOPE lock violation, RED exit 126 and 127, `TASK_CHECKS:` line | [run_task_checks.py](../../../skills/dev-implementation/resources/scripts/run_task_checks.py) | `tests/test_vint_task_checks.py` |
| Revert set and stack revert adapters | `skills/dev-implementation/resources/scripts/proof_revert.py` (new) | `tests/test_vint_proof_revert.py` |
| Proof worktree lifecycle and cache seeding | `skills/dev-implementation/resources/scripts/proof_workspace.py` (new) | `tests/test_vint_proof_workspace.py` |
| Negative-test proof, receipt, `d3nexus prove-tests` | `skills/dev-implementation/resources/scripts/prove_epic_tests.py` (new), [bin/d3nexus](../../../bin/d3nexus) | `tests/test_vint_prove_classification.py`, `tests/test_vint_prove_reuse_and_faults.py` |
| Gate 4 binding and `verification_integrity` switch | [verify_polyglot_registry.py](../../../skills/quality_check/resources/scripts/verify_polyglot_registry.py), [check-quality.schema.json](../../../skills/quality_check/resources/schemas/check-quality.schema.json) | `tests/test_vint_gate4_binding.py` |
| `Existing tests` and `Negative proof` sections, human-read flag, `EPIC_AUDIT:` line | [audit_epic.py](../../../skills/dev-implementation/resources/scripts/audit_epic.py) | `tests/test_vint_audit_and_flag.py` |
| Gate 4 verifier steps, final report, Top 3 totals, cold-diff briefs | [lifecycle_runner.py](../../../skills/dev-lifecycle/resources/scripts/lifecycle_runner.py), [run_external_review.py](../../../skills/dev-implementation/resources/scripts/run_external_review.py), [resume_context.py](../../../scripts/resume_context.py) | `tests/test_vint_reports_and_briefs.py` |
| End-to-end acceptance and suite registration | [verify.sh](../../../scripts/verify.sh) | `tests/test_vint_end_to_end_acceptance.py` |

## Module Contracts and Interfaces

### Runner Signals and Registry Data

Observed on the authoring host on 2026-12-13 (pytest 9.2.0, cargo 1.98.1, cargo-nextest 0.9.148).
Task 01 commits these outputs as fixtures; the rules below are written against them.

| Runner | Case | Exit | Distinguishing output | No tests ran |
| :--- | :--- | :--- | :--- | :--- |
| pytest | `-k` matches nothing | 5 | `1 deselected in` | yes |
| pytest | node ID does not exist | 4 | `no tests ran in` | yes |
| pytest | file does not exist | 4 | `ERROR: file or directory not found`, `no tests ran in` | yes |
| pytest | import error during collection | 4 | `1 error in` | no |
| cargo test | filter matches nothing | 0 | every `running N tests` line has `N = 0` | yes |
| cargo test | test build fails | 101 | `error: could not compile` | no |
| cargo nextest | filter matches nothing | 4 | `error: no tests to run` | yes |
| cargo nextest | test build fails | 101 | `error: could not compile` | no |

pytest returns exit 4 both when a test does not exist and when its module fails to import, so
neither the exit code nor a text marker is sufficient alone.

```python
def no_tests_ran(command: str, exit_code: int | None, output: str) -> bool: ...
```

- pytest: exit 5, or exit 4 with `no tests ran in`.
- cargo test: exit 0, at least one `running N test(s)` line, and every such line has `N = 0`.
- cargo nextest: exit 4 with `no tests to run`.
- Any other runner, or a `None` exit code: `False`.
- One rule exists for every runner that Task 01 records as `captured` in
  `tests/fixtures/vint_runner_output/MANIFEST.json`.

```python
@dataclass(frozen=True)
class InlineTestSplit:
    kind: str          # "none" | "trailing" | "unsplittable"
    production: str    # text before the trailing test module ("trailing" only)
    tests: str         # the trailing test module ("trailing" only)

def split_rust_inline_tests(source: str) -> InlineTestSplit: ...
```

- `trailing`: the only test content is one `#[cfg(test)] mod <name> { ... }` block that is the last
  top-level item. `production + tests == source`.
- `unsplittable`: a `#[cfg(test)]` or `#[test]` attribute appears anywhere else.
- `none`: no such attribute.

`StackDescriptor` gains `proof_keep_globs: tuple[str, ...]`, with the starting values from the
source spec, overridable by the key `proof_keep_globs` in `.agents/quality/<stack>-quality.json`.
`proof_keep_globs(repo_root: Path) -> tuple[str, ...]` returns the union across stacks, and
`is_proof_kept_path(rel_path: str, globs: Sequence[str]) -> bool` matches a glob without `/`
against the file name and any other glob against the whole path.

### Contract Grammar and Lock Detector

```python
@dataclass(frozen=True)
class AllowedPath:
    pattern: str
    new: bool
    amend: bool = False
    reason: str = ""

@dataclass(frozen=True)
class ExistingTestChange:
    path: str
    kind: str   # "changed-lines" | "deleted" | "renamed" | "skip-marker"

def existing_test_modifications(
    root: Path, base_rev: str, head_rev: str | None = None
) -> list[ExistingTestChange]: ...

def red_command_could_not_run(exit_code: int | None) -> bool: ...   # 126 or 127
def integrity_mode(root: Path) -> str: ...                          # "enforce" | "report"
```

- `ALLOWED_BULLET` accepts `(amend)` as a token. The text after the dash is `reason`.
- `existing_test_modifications` inspects test paths that exist at `base_rev`, plus the trailing test
  module of `.rs` files that exist at `base_rev`. `head_rev=None` means the working tree. Lines are
  compared with whitespace-only differences ignored. Appended lines are not a modification unless
  one matches the stack's `test_weakening` patterns.
- `integrity_mode` returns `report` only for the exact value `"report"`; anything else, including a
  missing or unreadable file, is `enforce`.

`check_task_contract.py --design` reports these problems:

| Condition | Problem text contains |
| :--- | :--- |
| `(amend)` without a reason | `(amend) requires a reason` |
| `(amend)` together with `(new)` | `(amend) cannot be combined with (new)` |
| Path neither exists nor is declared `(new)` by another task of the epic | `(amend) path does not exist` |
| Path is not a test path and has no inline tests | `(amend) path is not a test` |
| `(amend)` on a glob pattern | `(amend) requires an exact path` |

It also emits one warning, never a problem: `RED row <id> has no GREEN row with the same command`
([SE-09](#spec-errata)).

### Row Execution Changes

- `run_row`: a RED row whose exit code is 126 or 127 is `FAIL` with reason
  `command could not run (exit <n>)`, for every stack.
- `scope_row`: adds the violation `existing test modified without (amend): <path>` for each
  `ExistingTestChange` between `HEAD` and the working tree whose path is not matched by an
  `Allowed files` bullet carrying `(amend)`. In `report` mode the same text is stored in the
  record's `disclosed` list and the row outcome is unchanged.
- The last stdout line of `red`, `measure` and `verify` is
  `TASK_CHECKS: mode=<mode> result=<PASS|FAIL> passed=<n> failed=<n> blocked=<n> failing=<ids|none>`.
  The `Result:` and `Evidence:` lines are unchanged and stay directly above it.

### Proof Revert

```python
@dataclass(frozen=True)
class RevertPlan:
    merge_base: str
    revert_paths: tuple[str, ...]   # sorted, repository-relative
    kept_paths: tuple[str, ...]     # changed paths that stay at HEAD

@dataclass(frozen=True)
class RevertOutcome:
    unsplittable: tuple[str, ...]        # files with inline tests that were reverted whole
    probe_failures: dict[str, str]       # stack id -> probe output tail

def compute_revert_set(root: Path, merge_base: str, head: str = "HEAD") -> RevertPlan: ...
def apply_revert(worktree: Path, plan: RevertPlan) -> RevertOutcome: ...
```

- A changed path is kept when it is a test path, is under `.devtool/` or `.agents/`, or matches
  `proof_keep_globs`.
- Default adapter: `git checkout <merge_base> -- <path>` when the path exists at the merge base,
  removal otherwise.
- Rust adapter, for `.rs` paths: the four rules of the source spec (trailing module kept, added
  file reduced to kept `mod` declarations plus its test module, `mod` wiring re-appended, crate
  roots never removed). An `unsplittable` file is reverted whole.
- State probe, Rust: `cargo metadata --no-deps --format-version 1` when the worktree root has a
  `Cargo.toml`. A failing probe is recorded in `probe_failures`.

### Proof Workspace

```python
class ProofBlocked(Exception):
    reason: str

@dataclass(frozen=True)
class ProofWorkspace:
    path: Path
    head_sha: str
    cache_seed: str                 # "seeded" | "cold"
    cache_mounts: tuple[str, ...]

@contextmanager
def proof_worktree(source_wt: Path, name: str) -> Iterator[ProofWorkspace]: ...
```

- Path: `<primary checkout>/.worktrees/<name>-proof`, detached at the HEAD of `source_wt`.
- Before creation: `check_disk_budget`; level `BLOCK` raises `ProofBlocked("disk budget")`. A
  worktree already registered at the path is removed first.
- After creation: `manage_worker_pool.link_shared_caches(source_wt, path)`. A non-empty return
  gives `cache_seed="seeded"`; an empty one gives `"cold"` and one stderr line
  `warning: proof cache seed is cold`.
- On exit, including on exception: `git worktree remove --force` and `git worktree prune`.

### Proof Runner

```text
d3nexus prove-tests --epic-dir <epic_dir> --base <base_ref> [--row-timeout 600]
d3nexus prove-tests --command "<test command>" --base <base_ref> [--repo <path>] [--measure-out <file>]
```

- Output, one line per unit: `<task_stem> <row_id> <STATUS> <detail>`; an exempt task prints
  `<task_stem> - EXEMPT <reason>`.
- Last stdout line:
  `NEGATIVE_PROOF: status=<PASS|FAIL|BLOCKED> mode=<enforce|report|adhoc> proven=<n> not_proven=<n> unprovable=<n> blocked=<n> exempt=<n> cached=<yes|no>`.
- Exit code: 0 for `PASS` and for any status in `report` mode; 1 for `FAIL` or `BLOCKED`; 2 for a
  usage error. No receipt is written on exit 2 or on an unexpected exception.
- Epic mode refuses a dirty candidate worktree with `BLOCKED` and the detail
  `working tree not clean`.
- Rows run through `run_task_checks.run_command`, so `kit_env`, the heavy-slot semaphore and
  process-group timeouts apply.
- Ad hoc mode proves one command with no task contract and writes no receipt. `--measure-out`
  writes control and revert seconds, `cache_seed`, `cache_mounts`, the crate names from `Compiling`
  lines of each run, the proof worktree's size before removal, free-space delta, and whether the
  worktree was removed.
- `prove_epic_tests.py` imports `audit_epic` for `marked_done`. `audit_epic.py` imports
  `prove_epic_tests` inside the function that needs it, so there is no import cycle.

Receipt `build/quality/negative_proof.json`:

```json
{
  "schema": 1,
  "status": "PASS",
  "mode": "enforce",
  "head_sha": "<sha>",
  "code_tree_sha": "<compute_code_tree_fingerprint at HEAD>",
  "merge_base_sha": "<sha>",
  "rows_digest": "<sha256 of task stems, row ids and commands>",
  "cache_seed": "seeded",
  "cache_mounts": ["target"],
  "revert_set": ["src/discount.rs"],
  "rows": [
    {
      "task": "task_03_discount_guard",
      "row": "V1",
      "command": "cargo test -p cart --lib discount_guard",
      "status": "PROVEN",
      "detail": "",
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

A receipt is reused, with `cached=yes` and no worktree, when `code_tree_sha`, `merge_base_sha` and
`rows_digest` all match.

### Gate 4 Binding and Mode Switch

- `check-quality.schema.json` gains `"verification_integrity": {"enum": ["enforce", "report"]}`.
- `read_integrity_mode(repo_root: Path) -> str` in `verify_polyglot_registry.py`, same semantics as
  `task_contract.integrity_mode`.
- `mark_gate4_complete_on_receipt` gains the keyword `require_negative_proof: bool = False`. The
  command line `--mark-gate4-complete` and the runner's `run_gate4` pass `True`
  ([SE-12](#spec-errata)). When it is `True` and the mode is `enforce`, the function fails after
  its existing checks with one of these `reason` values:

| Condition | `reason` |
| :--- | :--- |
| Receipt absent, unreadable or not a JSON object | `negative_proof_missing` |
| `code_tree_sha` differs from the fingerprint at HEAD | `negative_proof_stale: receipt=<sha> head=<sha>` |
| `status` is not `PASS` | `negative_proof_status_<status>` |

### Audit and Human-Read Flag

`audit_epic.py --epic-dir <epic_dir> --base <base_ref> [--require-proof]`

- Section order: `Evidence`, `Legacy tasks`, `Protected paths`, `Anti-stub check`, `Existing tests`,
  `Negative proof`, `Grader amendments`, `Commits outside tasks`, `Gate 5 items`.
- `Existing tests` items: `<path> — amended, authorised by <task_stem>: <reason>` or
  `<path> — unauthorised (<kind>)`. An unauthorised item fails the audit in `enforce` mode.
- `Negative proof` items: every row that is not `PROVEN`, in the proof runner's line format;
  `missing receipt` or `stale receipt (<key>)` with `--require-proof`, which fails the audit in
  `enforce` mode; `not run` without the flag.
- Recorded RED evidence with exit 126 or 127 fails the `Evidence` section.
- `grader_text` renders `(amend)` and its reason, so a late opt-in shows under `Grader amendments`.
- After the unchanged `Result:` line, the last two stdout lines are:

```text
HUMAN_READ_REQUIRED: <yes|no> reasons=<comma-separated codes|none>
EPIC_AUDIT: result=<PASS|FAIL> human_read=<yes|no>
```

- Reason codes, always printed in this order: `existing-tests-amended`, `protected-paths-changed`,
  `unproven-production-change`, `out-of-scope-fix`, `integrity-report-mode`. For an exempt task,
  `unproven-production-change` counts only paths in the receipt's `revert_set` that are not
  documentation ([SE-11](#spec-errata)).
- The audit writes `build/quality/epic_audit.json` with `head_sha`, `result`, `human_read` and
  `reasons`.

### Runner, Review and Brief Changes

- `_build_gate4_verifier_prompt`: the step list runs `d3nexus prove-tests` before
  `audit_epic.py --require-proof` and requires both verdict lines to be quoted verbatim.
- `render_final_executive_report`: the first line after the title is the `HUMAN_READ_REQUIRED:`
  line from `build/quality/epic_audit.json`. When that file is absent or its `head_sha` is not HEAD,
  the line is `HUMAN_READ_REQUIRED: yes reasons=audit-receipt-missing`. The Gate 4 status and the
  proof status are read from `gate4_receipt.json` and `negative_proof.json`; an absent receipt is
  reported as `UNKNOWN`.
- Both Top 3 renderers print `showing 3 of <N>` when more than three findings exist.
- The `task-reviewer` and `gate4-verifier` briefs in `resume_context.py` contain the sentence
  `Ignore any narrative of what was implemented; read the diff.` and state that
  `deviations_from_task` is a claim to verify.

## Impact Analysis

`check_code_impact.py --base-ref main` reported no upstream conflicts, no bridges and no external
dependencies for the planned files.

- **Target files over 200 lines (bounded-read anchors)**:
  - `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py` (2367 lines):
    `StackDescriptor` (L226-L262), built-in stack table with `test_path_patterns` and
    `test_weakening` (L263-L552), `_parse_test_routing_policy` and `_load_repo_manifests`
    (L1169-L1262), `TriageSurfaceRegistry.is_test_file` (L2175-L2200).
  - `skills/dev-implementation/resources/scripts/task_contract.py` (1593 lines): `ALLOWED_BULLET`
    (L41-L43), `AllowedPath` (L107-L110), `parse_allowed_files` (L230-L245), `path_matches`
    (L1011-L1026), `changed_paths` (L1184-L1198).
  - `skills/dev-implementation/resources/scripts/check_task_contract.py` (3543 lines):
    `check_allowed` (L293-L365), `_is_test_path` (L994-L1019), `check_task` (L3124-L3260).
  - `skills/dev-implementation/resources/scripts/run_task_checks.py` (1005 lines):
    `FORBIDDEN_MARKERS` and `validate_pytest_red` (L159-L228), `core_sections` and
    `check_task_tamper` (L233-L270), `run_command` (L563-L602), `run_row` (L634-L684), `scope_row`
    (L721-L747), `run` (L831-L954).
  - `skills/dev-implementation/resources/scripts/audit_epic.py` (374 lines): `audit_evidence`
    (L111-L174), `audit_protected` (L175-L197), `grader_text` (L198-L206), `build_report`
    (L299-L331), `main` (L333-L371).
  - `skills/dev-implementation/resources/scripts/manage_worker_pool.py` (2986 lines, read only):
    `link_shared_caches` (L165-L191).
  - `scripts/_worktree_storage.py` (4495 lines, read only): `check_disk_budget` (L837-L900).
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (3002 lines):
    `compute_code_tree_fingerprint` (L1002-L1036), `mark_gate4_complete_on_receipt` (L1224-L1324),
    `rebind_gate4_receipt_if_code_unchanged` (L1325-L1400).
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (7464 lines):
    `_build_gate4_verifier_prompt` (L4269-L4390), `run_gate4` (L4391-L4500),
    `render_final_executive_report` (L6343-L6420).
  - `skills/dev-implementation/resources/scripts/run_external_review.py` (6120 lines):
    `top_risk_findings_section` (L5455-L5520).
  - `scripts/resume_context.py` (4586 lines): `task-reviewer` and `gate4-verifier` brief contracts
    (L3104-L3156).
  - `scripts/verify.sh` (726 lines): `SUITES` (L384-L650).
- **Downstream regression suites**:
  - `skills/dev-implementation/resources/scripts/test_audit_epic.py`, `test_run_task_checks.py`,
    `test_check_task_contract.py`, `test_check_epic_readiness.py`, `test_manage_worker_pool.py`,
    `test_run_external_review.py`.
  - `tests/test_lifecycle_runner.py`, `tests/test_polyglot_gate4.py`,
    `tests/test_plq_task_contract_polyglot.py`, `tests/test_task_contract_ergonomics_e2e.py`,
    `tests/test_g4t_pre_review_gate.py`, `tests/test_gfhs_fast_path_and_runner.py`,
    `tests/test_trc_reviewer_briefs_and_governance.py`, `tests/test_v142_task_contract_and_dispatch.py`.
- **Output consumers**: `run_external_review.py` (L1463) skips lines that start with `Result:`. No
  script parses the last stdout line of `run_task_checks.py` or `audit_epic.py`, so appending
  verdict lines after `Result:` is additive.

## Shared Contract Impact

None — self-contained feature inside `ai-agent-tools` (`shared-contracts/` is absent in this
repository).

## Integration Test Plan and Boundary Matrix

Integration test roots: tests
Protected paths: .agents/quality/**, .devtool/epic/verification_integrity/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/verification-integrity.xml tests/test_vint_runner_fixtures.py tests/test_vint_registry_signals.py tests/test_vint_amend_and_test_lock.py tests/test_vint_task_checks.py tests/test_vint_proof_revert.py tests/test_vint_proof_workspace.py tests/test_vint_prove_classification.py tests/test_vint_prove_reuse_and_faults.py tests/test_vint_gate4_binding.py tests/test_vint_audit_and_flag.py tests/test_vint_reports_and_briefs.py tests/test_vint_end_to_end_acceptance.py -> build/test-results/verification-integrity.xml

| Boundary | Producer | Consumer | Verification Tier |
| :--- | :--- | :--- | :--- |
| Runner output to "no tests ran" decision | Real runner fixtures, `_stack_lifecycle_registry.py` | `prove_epic_tests.py` | Tier A Unit over captured fixtures |
| `Allowed files` bullet to lock decision | `task_contract.py` | `run_task_checks.py` SCOPE row, `audit_epic.py` | Tier A Unit, Tier C1 Subprocess on a git fixture |
| Merge base and HEAD to reverted tree | `proof_revert.py` | `prove_epic_tests.py` | Tier C1 Git worktree |
| Epic worktree to proof worktree | `proof_workspace.py`, `link_shared_caches` | `prove_epic_tests.py` | Tier C1 Git worktree |
| Proof receipt to Gate 4 certification | `prove_epic_tests.py` | `verify_polyglot_registry.py`, `audit_epic.py` | Tier C1 Subprocess and receipt flow |
| Audit receipt to Gate 5 report | `audit_epic.py` | `lifecycle_runner.py`, Phase 4.1 prompt | Tier C1 Subprocess |
| Proof cost on a real Rust workspace | `prove_epic_tests.py --command` | Role 1.0 at Gate 5 | MEASURE, opt-in through `Needs` |

## Verification Environment

- **Data Isolation**: Every test builds its own git repository, linked worktrees and receipts inside
  a pytest `tmp_path`, with `GIT_CONFIG_GLOBAL=/dev/null` and `D3NEXUS_CACHE_ROOT=<tmp_path>/cache`.
  Test rows use `python3 -m pytest` and shell built-ins as the commands under proof, so no Rust,
  Dart or Swift toolchain is required by the suite. Captured runner output is committed as text
  fixtures with the temporary directory and the home directory replaced by `<TMP>` and `<HOME>`.
- **Forbidden Live Stores**: No test may read or write a real repository, a real `.worktrees/`
  directory, or `~/Library`. The single exception is Task 13, which runs only when Role 1.0 has
  named a repository through the variables below. In that repository it creates one detached
  worktree under `.worktrees/`, removes it before exiting, and changes no branch, index or working
  file.
- **Needs Variables** (Task 13 only; when any is unset the row is `BLOCKED` and the task stops and
  reports):
  - `VINT_RUST_REPO`: absolute path of a Rust repository with a warm `target/`.
  - `VINT_RUST_BASE`: a commit or ref in that repository; the range from it to `HEAD` must contain
    a production change that the test command exercises.
  - `VINT_RUST_TEST_CMD`: one test command, in the form a RED row would use, for example
    `cargo test -p <crate> --lib <filter>`.

## Comprehensive BDD Scenario Coverage

All 42 scenarios (`VINT-HP-01`..`VINT-HP-09`, `VINT-EC-01`..`VINT-EC-12`, `VINT-ST-01`..`VINT-ST-06`,
`VINT-AR-01`..`VINT-AR-05`, `VINT-FR-01`..`VINT-FR-10`) across Happy Path, Edge Cases, State
Transitions, Architecture and Isolation, and Fault Resilience are defined in
[bdd_scenarios.md](bdd_scenarios.md).

## Rollout Strategy and Mitigation

- **Eight waves on the two-slot pool**, as computed by `compute_execution_order.py --parallel`; tasks
  that run in parallel share no file:
  - **Wave 1**: [Task 01](task_01_runner_output_fixtures_and_test_support.md).
  - **Wave 2**: [Task 02](task_02_registry_runner_signals_and_rust_splitter.md) in parallel with [Task 06](task_06_proof_workspace.md), then [Task 09](task_09_gate4_binding_and_integrity_mode.md).
  - **Wave 3**: [Task 03](task_03_amend_grammar_and_existing_test_detector.md) in parallel with [Task 05](task_05_proof_revert_set_and_adapters.md).
  - **Wave 4**: [Task 04](task_04_task_checks_fail_closed_and_scope_lock.md) in parallel with [Task 07](task_07_prove_epic_tests_classification.md).
  - **Wave 5**: [Task 08](task_08_prove_reuse_faults_and_cli.md) in parallel with [Task 10](task_10_audit_existing_tests_proof_and_flag.md).
  - **Wave 6**: [Task 11](task_11_runner_report_and_cold_diff_briefs.md) in parallel with [Task 13](task_13_measure_proof_cost_on_real_rust_repo.md).
  - **Wave 7**: [Task 12](task_12_lifecycle_docs_and_changelog.md).
  - **Wave 8**: [Task 14](task_14_end_to_end_acceptance_and_suite_registration.md).
- **In-flight epics**: a consuming project sets `"verification_integrity": "report"` in
  `.agents/quality/check_quality.json`. The proof and the lock then disclose and never block, and
  the flag reads `yes` with `integrity-report-mode` whenever something would have failed.
- **Rollback**: reverting the epic merge commit restores 1.44.2 behaviour. The 1.44.2 grammar does
  not accept the `(amend)` token, and `parse_allowed_files` stops at the first bullet it cannot
  parse, so task files that use `(amend)` must have the marker removed after a rollback.
- **Self-application**: the tasks of this epic are validated by the kit version in the primary
  checkout, so none of them uses `(amend)`. The scripts that gate this epic are resolved from that
  checkout as well and stay on 1.44.2 until the epic lands; this was not verified for every
  invocation path. If a verifier runs the worktree copies instead, `prove-tests` from the worktree
  must run before `--mark-gate4-complete`. The epic's RED rows are pytest node IDs under `tests/`,
  which the proof can run. Task 14 exercises the full chain on a fixture epic either way.

## Kanban Tasks Breakdown

1. [Task 01: Capture Real Runner Output as Fixtures and Add the Shared Fixture-Epic Test Support](task_01_runner_output_fixtures_and_test_support.md) — Capture real "no tests ran" and
   build-break output from pytest, cargo test and cargo nextest (best effort for flutter, swift and
   node) as sanitised fixtures, and add the shared fixture-epic builder used by later tests.
2. [Task 02: Add Runner No-Tests Rules, the Rust Inline-Test Splitter and Proof Keep Globs to the Stack Registry](task_02_registry_runner_signals_and_rust_splitter.md) — `no_tests_ran`,
   `split_rust_inline_tests` and `proof_keep_globs` in `_stack_lifecycle_registry.py`.
3. [Task 03: Add the (amend) Grammar, the Existing-Test Modification Detector and the Integrity Mode Reader](task_03_amend_grammar_and_existing_test_detector.md) — `(amend)` grammar, the modification
   detector and the mode reader in `task_contract.py`; design-time rules in
   `check_task_contract.py`.
4. [Task 04: Fail RED Rows That Cannot Run, Enforce the Existing-Test Lock in the SCOPE Row and Print a Verdict Line](task_04_task_checks_fail_closed_and_scope_lock.md) — RED exit 126 and 127, the SCOPE lock
   violation and the `TASK_CHECKS:` line in `run_task_checks.py`.
5. [Task 05: Compute the Revert Set and Restore It With the Default and Rust Adapters](task_05_proof_revert_set_and_adapters.md) — New `proof_revert.py`: revert set, default adapter,
   Rust adapter and state probe.
6. [Task 06: Create and Remove the Proof Worktree With Disk Budget and Cache Seeding](task_06_proof_workspace.md) — New `proof_workspace.py`: proof worktree lifecycle, disk budget
   and cache seeding.
7. [Task 07: Prove RED Rows With a Control Run and a Revert Run and Write the Receipt](task_07_prove_epic_tests_classification.md) — New `prove_epic_tests.py`: proof units, control
   and revert runs, the status table, receipt and verdict line.
8. [Task 08: Add Receipt Reuse, Precondition Refusals, Probe Handling, Ad Hoc Mode and the prove-tests Subcommand](task_08_prove_reuse_faults_and_cli.md) — Receipt reuse, clean-tree refusal, probe handling,
   crash safety, ad hoc mode with `--measure-out`, and `d3nexus prove-tests`.
9. [Task 09: Bind Gate 4 Certification to the Proof Receipt and Add the verification_integrity Switch](task_09_gate4_binding_and_integrity_mode.md) — `verification_integrity` in the schema and the
   proof binding in `mark_gate4_complete_on_receipt`.
10. [Task 10: Audit Existing-Test Modifications and the Proof Receipt, and Print the Human-Read Flag](task_10_audit_existing_tests_proof_and_flag.md) — `Existing tests` and `Negative proof`
    sections, `HUMAN_READ_REQUIRED:` and `EPIC_AUDIT:` lines, `--require-proof` and
    `epic_audit.json` in `audit_epic.py`.
11. [Task 11: Drive the Gate 4 Steps and the Final Report From Receipts, Disclose Top 3 Truncation and Add Cold-Diff Brief Sentences](task_11_runner_report_and_cold_diff_briefs.md) — Gate 4 verifier steps, receipt-driven final
    report, Top 3 totals and cold-diff brief sentences.
12. [Task 12: Document the Proof, the Existing-Test Lock, (amend) and the Human-Read Flag in Skills and References](task_12_lifecycle_docs_and_changelog.md) — Reference and skill prose for the proof, the lock,
    `(amend)` and the flag; `CHANGELOG.md`.
13. [Task 13: Measure the Cost of the Proof on a Real Rust Repository](task_13_measure_proof_cost_on_real_rust_repo.md) — MEASURE the proof on a real Rust repository
    named by Role 1.0 and record the numbers for Gate 5.
14. [Task 14: Certify the Full Chain on a Fixture Epic in Both Modes and Register the Suites](task_14_end_to_end_acceptance_and_suite_registration.md) — End-to-end acceptance on a fixture
    epic in both modes, and registration of every new suite in `scripts/verify.sh`.

## Spec Errata

- **[SE-01] "No tests ran" needs the exit code, and the markers do not live in the registry today (Ref: Source Spec, Stack Adapters and Rust Inline Tests)**: the spec describes text markers "held in the registry next to the existing pytest markers". `FORBIDDEN_MARKERS` is in `run_task_checks.py` (L159), and live output shows pytest returning exit 4 for both a missing test and a collection import error. The detector is therefore a function of command, exit code and output, and it is added to `_stack_lifecycle_registry.py`. `FORBIDDEN_MARKERS` is left as it is.
- **[SE-02] The SCOPE row compares the working tree with `HEAD`, not with the merge base (Ref: Source Spec, Enforcement Points)**: `run_task_checks.py` receives no base ref. In the SCOPE row a test file tracked at the worktree's `HEAD` is treated as pre-existing, which also covers a test written by an earlier task of the same epic. The audit keeps the merge-base definition. Consequently `--design` accepts `(amend)` on a path that another task of the epic declares `(new)`.
- **[SE-03] `cache_seed` is `seeded` or `cold`, not `cow` (Ref: Source Spec, Receipt and Gate 4 Binding)**: `link_shared_caches` returns the mounted paths and does not report whether a mount was cloned or copied. The receipt records `cache_seed` and the list `cache_mounts`.
- **[SE-04] Verdict line and row lines (Ref: Source Spec, Fail-Closed Fixes and Verdict Lines)**: the `NEGATIVE_PROOF:` line gains `mode=`. Row lines follow the `run_task_checks.py` shape `<task> <row> <STATUS> <detail>` without parentheses.
- **[SE-05] Receipt gains `head_sha` and `revert_set` (Ref: Source Spec, Receipt and Gate 4 Binding)**: the audit computes `unproven-production-change` for an exempt task by intersecting the task's committed paths with `revert_set`, without recomputing the revert set.
- **[SE-06] Ad hoc mode (Ref: Source Spec, Testing Strategy)**: the MEASURE task needs to run the proof in a repository that has no task contracts for the measured range. `prove-tests --command` proves one command and writes no receipt.
- **[SE-07] The audit writes `build/quality/epic_audit.json` (Ref: Source Spec, Human Read Required Flag)**: the spec has the runner print the flag line without saying where it comes from. The runner reads this file and prints `reasons=audit-receipt-missing` when it is absent or stale.
- **[SE-08] Runners not captured (Ref: Source Spec, Stack Adapters and Rust Inline Tests)**: `gradle` and `pnpm` are not installed on the authoring host, so no rule is written for Gradle or Vitest. Flutter, Swift and Node output is captured by Task 01 when the runner works offline. For a runner without a rule, a revert run is classified by exit code alone.
- **[SE-09] The RED and GREEN same-command rule is a warning (Ref: Source Spec, Control and Revert Runs)**: the spec says the canonical tables already follow this shape. The canonical pytest table in `task-template-examples.md` uses a node ID for RED and the whole file for GREEN, so a problem would reject existing task files. The control run enforces the property at Gate 4.
- **[SE-10] `report` mode skips the proof binding entirely (Ref: Source Spec, Receipt and Gate 4 Binding)**: the spec accepts "any status" in `report` mode; a missing or stale receipt is accepted as well, and the audit discloses it.
- **[SE-11] Documentation paths do not count as an unproven production change (Ref: Source Spec, Human Read Required Flag)**: the spec puts prose in the revert set and also says a documentation-only task stays quiet. For the `unproven-production-change` trigger on an exempt task, paths ending in `.md`, `.mdx`, `.rst`, `.txt` or `.adoc` are ignored.
- **[SE-12] The proof binding is on by default at the command line, not in the function (Ref: Source Spec, Receipt and Gate 4 Binding)**: six existing test files call `mark_gate4_complete_on_receipt` directly on fixtures that have no proof receipt. The function keeps its behaviour for those callers through a keyword that defaults to `False`. The two entry points the lifecycle uses, `--mark-gate4-complete` and `run_gate4`, always pass `True`. Existing tests that certify through those two entry points get a proof receipt added to their fixture; no assertion changes.
