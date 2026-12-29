# Verification Row Grammar and Diagnostics Reference

This document provides the canonical grammar rules, command syntax, and diagnostic behavior enforced by `check_task_contract.py`, `task_contract.py`, and `run_task_checks.py` for task `## Verification` tables.

## Table of Contents

- [Overview](#overview)
- [Rule 1: Escaped Pipes in Table Cells](#rule-1-escaped-pipes-in-table-cells)
- [Rule 2: Environment Variable Prefixing](#rule-2-environment-variable-prefixing)
- [Rule 3: Search Patterns Containing Slashes](#rule-3-search-patterns-containing-slashes)
- [Rule 4: Evidence Files Declarations](#rule-4-evidence-files-declarations)
- [Rule 5: Portable CLI and Kit Runtime Injection](#rule-5-portable-cli-and-kit-runtime-injection)
- [Rule 6: Dynamic Code Fencing for Embedded Tasks](#rule-6-dynamic-code-fencing-for-embedded-tasks)
- [Rule 7: Mandatory REGRESSION Coverage and Full Allowed-Files TIER-B Scope](#rule-7-mandatory-regression-coverage-and-full-allowed-files-tier-b-scope)
- [Rule 8: Definition of Done Checkbox Lock with status: "done"](#rule-8-definition-of-done-checkbox-lock-with-status-done)
- [Rule 9: The `(amend)` Marker for Pre-Existing Tests](#rule-9-the-amend-marker-for-pre-existing-tests)
- [Implicit Protected Paths Provenance](#implicit-protected-paths-provenance)

## Overview

Task contracts enforce strict validation over Verification tables to guarantee reproducible automated test execution across machines, platforms, and AI agent runtimes. This reference outlines the syntactic and semantic rules enforced during static design checks (`check_task_contract.py --design`) and task execution (`run_task_checks.py verify`).

## Rule 1: Escaped Pipes in Table Cells

Markdown tables use the pipe character (`|`) to delimit columns. When a shell command inside a table cell contains a pipeline operator or logical OR (`|` or `||`), it must be escaped with a backslash (`\|`).

- **Authoring syntax**: Write `\|` inside table command cells, for example: `env MODE=strict python3 tool.py \| grep -c ok`.
- **Parser unescaping**: `task_contract.py` unescapes `\|` back to `|` when parsing table rows. Reviewers and automated tools must treat `\|` as valid escaped syntax rather than broken command formatting.

## Rule 2: Environment Variable Prefixing

Inline shell environment variable assignments must always be explicitly prefixed with `env`.

- **Forbidden syntax**: `FOO=bar pytest tests/unit/test_sample.py`
  - *Diagnostic*: `check_grounding` reports `"inline environment assignment 'FOO=bar' must be prefixed with 'env' (e.g. 'env FOO=bar ...')"` because shlex parses bare `FOO=bar` as an executable name rather than an assignment.
- **Allowed syntax**: `env FOO=bar pytest tests/unit/test_sample.py`
  - The `env` prefix allows POSIX argument parsing and wrapper stripping across all supported shell runners.

## Rule 3: Search Patterns Containing Slashes

Subcommands invoking search utilities (`grep`, `egrep`, `fgrep`, `rg`, `sed`, `awk`) frequently use regex patterns containing slashes (such as `grep -E 'foo/bar/baz' README.md` or `sed 's/foo/bar/g' file.txt`).

- **Diagnostic behavior**: `command_paths()` automatically skips the pattern argument (the token following `-e`/`--regexp`, or the first non-flag positional argument when no `-e`/`-f` flag is present).
- **Result**: The search pattern is excluded from path extraction so patterns with slashes are not falsely flagged as missing repository files.

## Rule 4: Evidence Files Declarations

Tasks that produce persistent verification artifacts (such as baseline comparisons, diff outputs, or contract snapshots) must declare them in an explicit `Evidence files:` subsection under `## Files`.

- **Declaration syntax**:
  ```markdown
  ## Files

  Allowed files:
  - `src/feature.py`

  Evidence files:
  - `.devtool/epic/my_epic/evidence/baseline.txt` (new)
  ```
- **Done gate enforcement**: `evaluate_done_gate()` verifies that every declared evidence file exists on disk and is non-empty (> 0 bytes) upon task completion.

## Rule 5: Portable CLI and Kit Runtime Injection

Verification rows must be portable across machines, accounts, profiles, and environments.

- **Forbidden paths**: Hardcoded user directories or cache roots (`/Users/`, `/home/`, `~/`, `.claude/plugins/cache/`, `.gemini/config/plugins/`) are strictly rejected with a contract error.
- **Portable execution**:
  - Use `d3nexus <subcommand>` (e.g. `d3nexus check-doc --require-toc README.md`).
  - Or use `$D3NEXUS_KIT/<path>` when referencing kit resources.
- **Runtime injection**: `run_task_checks.py` and `check_epic_readiness.py` automatically inject `D3NEXUS_KIT` and prepend `<kit_root>/bin` to child process `PATH` without mutating parent process environment variables.

## Rule 6: Dynamic Code Fencing for Embedded Tasks

When task contracts or BDD scenarios embed code blocks, task mirrors or HLD sections must use dynamic outer fence calculation:

- **Fence rule**: The outer fence must have length `N = max(4, max_inner_backtick_run + 1)`.
- **Rendering engine**: `sync_task_status.py render` automatically calculates the maximum internal backtick run and promotes outer fences to guarantee parseable markdown across nested code snippets.

## Rule 7: Mandatory REGRESSION Coverage and Full Allowed-Files TIER-B Scope

- **Supported phases**: `RED`, `MEASURE`, `GREEN`, `REGRESSION`, `TIER-B`, `TIER-C`.
- **Mandatory regression coverage**: A task's `Verification` table must never run only a newly created unit test file when existing production modules are touched. Include at least one `REGRESSION` row (or expand `GREEN`/`TIER-C`) running the full test suite of the touched module and every test listed under *Downstream Callers* in `## Impact Analysis & Blast Radius`. When a task alters harness, environment, or dispatch plumbing, include a `REGRESSION` row exercising that harness/environment under isolated env vars.
- **Full `Allowed files` `TIER-B` coverage**: Static lint/format (`ruff check`, `ruff format --check` or stack equivalent via `TierBContractAdapter` in `_stack_lifecycle_registry.py`) and type-check (`mypy --strict` or stack equivalent) must cover **all** source and test files in `Allowed files` for every active touched stack (`python`, `flutter`, `rust`, `web`, `android`, `ios`), not just a single source file. Add `lint-imports` or the stack's boundary/architecture check when cross-module imports, domain layers, or manifests are touched.
- **Multi-suite `REGRESSION` rows**: A `REGRESSION` row joining multiple test suites must be run once on the base branch before freezing, or split into one row per suite.

## Rule 8: Definition of Done Checkbox Lock with status: "done"

- **Authoring syntax**: Write `## Definition of Done` items as checkboxes `- [ ] <criterion> (V2, V3)` (or `(Gate 5)` for human-only review items).
- **Completion lock**: Setting frontmatter `status: "done"` (or a non-null `completedAt`) while any non-`(Gate 5)` `- [ ]` checkbox remains in `## Definition of Done` is rejected by `check_task_contract.py`, `evaluate_done_gate()` (`run_task_checks.py status`), `sync_task_status.py task <id> done`, and `audit_epic.py`. `(Gate 5)` checkboxes stay unchecked through Stage 3 and are surfaced at Phase 4.1 Gate 5 via `audit_epic.py`. After `run_task_checks.py verify` passes, the implementer must tick every non-`(Gate 5)` checkbox to `- [x]` and append a brief mechanical result summary after the row reference (e.g. `- [x] Criterion (V2, V3) — exit 0, 42 passed`).

## Rule 9: The `(amend)` Marker for Pre-Existing Tests

A task may modify a test that exists at the merge base only when the `Allowed files` bullet for that file carries `(amend)` and a reason after the dash. What the lock covers, and where it is enforced, is defined in [gate4-semantic-integrity.md](../../dev-implementation/references/gate4-semantic-integrity.md#existing-test-lock).

- **Authoring syntax**:
  ```markdown
  Allowed files:
  - `src/session/verify.py`
  - `tests/unit/test_verify.py` (amend) — BDD-AUTH-12 changes the expired-token status from 500 to 401
  ```
- **Tokens before the dash only**: `(new)` and `(amend)` are annotation tokens only before the dash of a bullet. The text after the dash is the reason and is never parsed for tokens, so `(amend)` written inside a reason opts nothing in.
- **Who writes it**: Role 2.1 only, at design time (Role 1.0 sees it in the Gate 2 task list) or later through the fix-planner or epic-update path. The `Files` section is tamper-locked, so an implementer cannot grant itself the marker; a late opt-in shows under `Grader amendments` in the audit.
- **Design-time problems** (`check_task_contract.py --design`):

  | Condition | Problem text contains |
  | :--- | :--- |
  | `(amend)` without a reason | `(amend) requires a reason` |
  | `(amend)` together with `(new)` | `(amend) cannot be combined with (new)` |
  | Path neither exists nor is declared `(new)` by another task of the epic | `(amend) path does not exist` |
  | Path is not a test path and has no inline tests | `(amend) path is not a test` |
  | `(amend)` on a glob pattern | `(amend) requires an exact path` |

- **`(delete)`**: marks a file that the task only deletes. It needs an exact path of an existing file, or of one that another task of the epic creates, and it cannot be combined with `(new)`. A pre-existing test needs `(delete)` and `(amend)` with a reason. A deleted file is left out of the `TIER-B` coverage, the anchors and the repeat rule below. The done gate refuses the task while the file exists (`condition 10`).
- **A Playwright spec runs three times**: when a task adds or changes a Playwright spec, one `GREEN` or `TIER-C` row must run it with `--repeat-each=3` or more. Only these commands count, also after `env NAME=value`: `playwright test`; `npx playwright test`, with `--no-install`, `--yes` or `-y`; `npm exec -- playwright test`, with `--prefix <dir>`; `node <path>/@playwright/test/cli.js test`; and one of these behind `--test-cmd` of a wrapper script that has this option (`python3 scripts/run_web_e2e.py --test-cmd npx --no-install playwright test <spec> --repeat-each=3`). Keep the `--` of `npm exec`: without it npm takes `--repeat-each` for itself and the spec runs once. Without a file filter the command counts for every spec. Epics past Gate 2 are not checked again.
- **What counts as a Playwright spec** (a `*.spec.*` or `*.test.*` script of the Allowed files): the first rule that applies decides. (1) The file filter of a `playwright test` command of the task selects it: it is one. (2) A command of another test runner (such as Vitest, Jest or `node --test`) in a `RED`, `GREEN`, `REGRESSION` or `TIER-C` row runs it: it is not one. (3) The file exists: it is one when it imports `@playwright/test`, directly or through one relative import. (4) The file is new and no command runs it: it is one when more than half of the files beside it with the same two suffixes import `@playwright/test`.

- **Test paths**: a path is a test path when the stack's built-in test-file rules match it or a configured `test_routing` glob (`canonical_test_globs` or `lcov_unit_test_globs` in `.agents/quality/<stack>-quality.json`) does. The lock, the proof's revert set and the `(amend)` rule all use this one classifier, so a configured test directory is locked and stays at HEAD in the proof. A routing glob never classifies a `.rs` file as a test path (HLD SE-25): for a `.rs` path only the built-in rule applies, for example a file under a `tests/` directory. Every other `.rs` file is production code whose inline tests the lock and the Rust revert adapter handle separately. A Rust integration test kept in an unconventional directory is therefore reverted with the code and its row is `UNPROVABLE`, which raises `HUMAN_READ_REQUIRED`, never a false `PROVEN`.
- **`proof_keep_globs`** (optional key in `.agents/quality/<stack>-quality.json`): a non-empty array of non-empty strings that replaces the stack's built-in globs of manifests, lockfiles and toolchain pins. A changed path that matches one stays at HEAD in the proof. A glob without `/` matches the file name; any other glob matches the whole path. Any other shape is reported as `invalid_proof_keep_globs`.
- **No design-time RED/GREEN warning**: `--design` emits no finding for a RED row without a GREEN row of the same command (SE-22). The proof's control run enforces it at Gate 4: a RED command that does not pass at HEAD gives `BLOCKED control failed: ...`, so write each RED command so that it passes once the task is implemented.

## Implicit Protected Paths Provenance

When verification rows execute tracked scripts (such as `scripts/verify.sh` or `python3 scripts/tool.py`), those scripts become implicit protected paths to prevent accidental modification during implementation tasks.

- **Default compact 1-line `PASS` output**: To preserve agent token budgets, `check_task_contract.py` emits exactly one line on `PASS` by default:
  `Result: 0 problems — PASS`
- **Opt-in `--verbose` and `--json` provenance**: Pass `--verbose` to print full provenance before the result line (`Implicit protected paths: scripts/tool.py (task_01:V1), scripts/verify.sh (task_02:V3)`), or `--json` for structured output (`status`, `problems`, `warnings`, `implicit_protected_paths`). On `FAIL`, all problems and `Implicit protected paths:` are always expanded automatically.
- **Canonical `# tier: C2` marker (`TierCTaxonomy`)**: `TIER-C` rows that run heavy E2E/device/simulator/browser suites MUST carry the trailing command comment `# tier: C2` (`#\s*tier:\s*C2\b`, case-insensitive) and declare a non-empty `Needs:` variable documented in HLD `## Verification Environment`. `TierCTaxonomy` hard-fails `# tier: C2` rows missing `Needs:` (and invalid/zero-match HLD `Integration test roots:`), while emitting non-blocking stderr warnings for unlabeled heuristic heavy-runtime commands (`integration_test/`, `connected*AndroidTest`, `xcodebuild test`, `playwright test`).
