---
id: "task_01_parser_builtin_and_kit_cli_flags"
status: "done"
priority: "high"
assignee: null
epic: "readiness_packaging_and_contract_parser_hardening"
dueDate: null
created: "2026-12-21T20:45:00+07:00"
modified: "2026-12-21T15:58:52Z"
completedAt: "2026-12-21T15:58:52Z"
labels: ["feature", "contract-parser"]
order: "a01"
review_tier: "full"
---

# Task 01: Core Parser Hardening, Builtin Guard, and Kit-CLI Flag Validator

Epic: [readiness_packaging_and_contract_parser_hardening](../../epic/readiness_packaging_and_contract_parser_hardening/readiness_packaging_and_contract_parser_hardening.md)

## Requirement Analysis

Resolve six core parser and CLI-flag validation defects (`#2164`, `#2181`, `#2261`, `#2354`, `#2057`, `#2351`; `LCD-1`):

1. **POSIX builtin exclusion and file check in `program_of` (`#2164`)**: In `skills/dev-implementation/resources/scripts/task_contract.py` (`L1083-L1135`), add `SHELL_BUILTINS` (`test`, `[`, `true`, `false`, `cd`, `set`, `echo`, `printf`, `export`, `unset`, `command`, `builtin`, `exec`) so shell builtins never resolve as implicit protected paths, and require `(root / candidate).is_file()` before returning `candidate`.
2. **Wrapper-agnostic Python capability matching (`#2181`)**: In `skills/dev-implementation/resources/scripts/check_task_contract.py` (`L1100-L1140`, `L1570-L1626`), add `_strip_command_wrappers` to strip `uv run`, `poetry run`, `env VAR=val`, leading interpreter paths (`.../python`, `.../python3`, `.../.venv/bin/<tool>`), and `-m` on both registered capability prefixes and command subcommands in `_matches_python_cap`.
3. **Inline `-c`/`-e` skip, `task_*` evidence, same-task `(new)` dirs, glob grounding, and strict `Allowed files` bullets (`#2261`, `#2354`)**:
   - In `command_paths()` (`L868-L934`), when `prog` is in `tc.INTERPRETERS`, skip the inline code token following `-c` or `-e` (and `-c=...`/`-e=...`).
   - Remove the silent `not Path(entry.pattern).name.startswith("task_")` filter at `L837` and `L3909` so `task_*` evidence files are accepted.
   - In `check_allowed()` (`L473-L545`), include the current task's own `(new)` entries in `planned_dirs_pool`, and call `tc.find_unparseable_allowed_bullets(text)` to emit an explicit `FAIL` problem for any `- ` bullet under `Allowed files:` that fails `ALLOWED_BULLET`.
   - In `check_grounding()` (`L936-L995`), match row path tokens against `created` via `any(tc.path_matches(p, path) or tc.path_matches(path, p) for p in created)` instead of exact `path not in created`.
4. **Kit-script CLI flag validation (`#2057`, `#2351`, `LCD-1`)**:
   - Extend `task_contract.py:check_bdd_traceability_plan_flags` (`L774-L814`) to validate both `plan` (`--scenarios`, `--tasks`) and `tests` (`--scenarios`, `--roots` — matching `check_bdd_traceability.py:L263-L264` where both are required).
   - Add `check_kit_script_cli_flags` in `check_task_contract.py` (`--design`) to scan Verification rows and inline/fenced code in `## Decisions Already Made` for kit-owned Python scripts (`$D3NEXUS_KIT/.../*.py`, `scripts/*.py`, `skills/.../scripts/*.py`), model the parser/subparser hierarchy (root options, per-subparser options, `parents=[...]`, automatic `-h`/`--help`, stopping at `--`) via static AST inspection of `add_argument(...)` calls, and fail on unknown `--flag` options for the selected parser/subcommand.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `skills/dev-implementation/resources/scripts/check_task_contract.py`
- `tests/test_rpcph_parser_and_cli_flags_integration.py` (new)

Read-only context:
- `.devtool/epic/readiness_packaging_and_contract_parser_hardening/readiness_packaging_and_contract_parser_hardening.md`
- `.devtool/epic/readiness_packaging_and_contract_parser_hardening/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/test_check_task_contract.py`
- `tests/test_phase2a_validator_parity.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Static AST inspection of `add_argument(...)` calls (`LCD-1`) keeps `--design` fast, deterministic, and free of subprocess side effects; if a script cannot be resolved under the kit root or parsed, skip unknown-flag checks rather than crashing.
- Snapshot `.devtool/state/` excluding `quality_active.json`, `.quality_active.lock`, `*.lock`, `*.tmp`, and `.tmp-*` in `RPCPH-HP-01` as the live-store sentinel.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/task_contract.py` (`1747` lines): `program_of` (`L1083-L1135`), `parse_allowed_files` (`L238-L260`), `check_bdd_traceability_plan_flags` (`L774-L814`), plus new `SHELL_BUILTINS` and new `find_unparseable_allowed_bullets`.
  - `skills/dev-implementation/resources/scripts/check_task_contract.py` (`4002` lines): `check_allowed` (`L473-L545`), `check_duplicate_new_claims` (`L825-L849`), `command_paths` (`L868-L934`), `check_grounding` (`L936-L995`), `_cap_tool_prefix` (`L1100-L1130`), `_matches_python_cap` (`L1570-L1626`), `check_task` (`L3571-L3660`), `main` (`L3895-L3925`), plus new `_strip_command_wrappers` and new `check_kit_script_cli_flags`.
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_check_task_contract.py`, `tests/test_phase2a_validator_parity.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: RPCPH-HP-01, RPCPH-EC-01, RPCPH-ST-01, RPCPH-AR-01, RPCPH-FR-01

```gherkin
Scenario: [RPCPH-HP-01] [Tier C - Integration] program_of ignores shell builtin test, Python cap matcher unwraps non-uv launchers, and live-store sentinel stays intact
Given a temporary git repository with a tracked "test/sample_test.py" file, a tracked "scripts/tool.py" file, ".agents/quality/python-quality.json" registering "uv run ruff check" and "uv run mypy --strict", a task whose Verification table runs "test -z \"$(git status --porcelain)\"" alongside "$VENV/bin/ruff check src/app.py" and "python3 -m mypy --strict src/app.py", and a pre-run snapshot of checkout ".devtool/state/" excluding "quality_active.json", ".quality_active.lock", "*.lock", "*.tmp", and ".tmp-*"
When "task_contract.program_of()" and "check_task_contract.py --design" execute on the temporary repository
Then "program_of('test -z \"$(git status --porcelain)\"', root)" returns None while "program_of('python3 scripts/tool.py', root)" returns "scripts/tool.py", "check_task_contract.py --design" exits 0 with 0 problems, and the post-run ".devtool/state/" snapshot matches the pre-run snapshot byte-for-byte

Scenario: [RPCPH-EC-01] [Tier C - Integration] command_paths skips -c/-e inline code payloads, accepts task_* evidence files, and allows same-task (new) nested directories and globs
Given a temporary git repository and a task that declares "- `packages/new_pkg` (new)" and "- `packages/new_pkg/lib/src/core.py` (new)" and "- `packages/new_pkg/**` (new) — package sources", an Evidence file ".devtool/epic/demo/evidence/task_01_proof.json (new)", and a Verification row running "python3 -c \"import sys; print('a/b/c')\"" plus a row referencing "packages/new_pkg/lib/src/core.py"
When "check_task_contract.py --design" executes
Then the validator exits 0 with 0 problems, does not treat "'a/b/c'" as a missing path, accepts "task_01_proof.json", and resolves both the nested "(new)" file and glob-matched row path

Scenario: [RPCPH-ST-01] [Tier C - Integration] Kit-script CLI flag validator accepts valid flags across both Verification rows and Decisions Already Made prose
Given a temporary git repository and a task whose Verification row calls "check_bdd_traceability.py tests --scenarios .devtool/epic/demo/bdd_scenarios.md --roots tests/" and whose Decisions Already Made prose quotes "python3 $D3NEXUS_KIT/scripts/dev_config.py dispatch --persona programmer --mode write --role orchestrator"
When "check_task_contract.py --design" executes
Then the validator exits 0 with 0 problems after verifying every "--flag" against the scripts' AST-parsed argparse definitions

Scenario: [RPCPH-AR-01] [Tier C - Integration] task_contract.program_of never resolves a tracked directory or shell builtin as an implicit protected path
Given a temporary git repository with tracked directories "test/", "set/", and "true/" containing tracked files underneath
When "task_contract.program_of()" evaluates "test -f README.md", "[ -f README.md ]", "set -e", and "true"
Then every call returns None and "check_task_contract.py --verbose" reports "Implicit protected paths: none"

Scenario: [RPCPH-FR-01] [Tier C - Integration] check_task_contract rejects unparseable Allowed files bullets, missing check_bdd_traceability tests flags, and invented kit-script flags in Decisions prose
Given a temporary git repository and tasks containing (a) "- `src/app.py` (new): trailing prose" under Allowed files, (b) a Verification row calling "check_bdd_traceability.py tests" without "--scenarios" or "--roots", and (c) Decisions Already Made prose calling "sync_contracts.py ack --notes 'hello'" where "--notes" does not exist
When "check_task_contract.py --design" executes on each task
Then every task fails with exit 1 naming the unparseable Allowed bullet, the missing "check_bdd_traceability.py tests" required flags, and the unknown "--notes" option on "sync_contracts.py"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rpcph_parser_and_cli_flags_integration.py::test_rpcph_hp_01_program_of_builtin_and_wrapper_strip` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rpcph_parser_and_cli_flags_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_check_task_contract.py tests/test_phase2a_validator_parity.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/task_contract.py skills/dev-implementation/resources/scripts/check_task_contract.py tests/test_rpcph_parser_and_cli_flags_integration.py && ruff format --check skills/dev-implementation/resources/scripts/task_contract.py skills/dev-implementation/resources/scripts/check_task_contract.py tests/test_rpcph_parser_and_cli_flags_integration.py && mypy skills/dev-implementation/resources/scripts/task_contract.py skills/dev-implementation/resources/scripts/check_task_contract.py tests/test_rpcph_parser_and_cli_flags_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/rpcph-task-01.xml tests/test_rpcph_parser_and_cli_flags_integration.py` | exit 0; results build/test-results/rpcph-task-01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-implementation/resources/scripts/task_contract.py:1083-1135`)**:
  - Add `SHELL_BUILTINS = frozenset({"test", "[", "true", "false", "cd", "set", "echo", "printf", "export", "unset", "command", "builtin", "exec"})`.
  - In `program_of(command, root)`, return `None` when `candidate` is in `SHELL_BUILTINS` or `not (root / candidate).is_file()`.
- **Source (`skills/dev-implementation/resources/scripts/task_contract.py:238-260, 774-814`)**:
  - Add `find_unparseable_allowed_bullets(task_text: str) -> list[str]` scanning lines after `Allowed files:` until a blank line or next non-bullet heading (`Read-only context:`, `Evidence files:`, `## `), returning any line starting with `"- "` that fails `ALLOWED_BULLET.match(line)`.
  - Extend `check_bdd_traceability_plan_flags(command: str)` so `tests` subcommand requires both `--scenarios` and `--roots` (matching `check_bdd_traceability.py:L263-L264`).
- **Source (`skills/dev-implementation/resources/scripts/check_task_contract.py:473-545, 825-995, 1100-1140, 1570-1626, 3895-3925`, `LCD-1`)**:
  - Add `_strip_command_wrappers(tokens: Sequence[str]) -> list[str]` removing `uv run`, `poetry run`, `env VAR=val`, leading Python interpreter paths + `-m`, and normalizing tool executable paths (`$VENV/bin/ruff` -> `ruff`, `/path/to/mypy` -> `mypy`). Use it in `_matches_python_cap` so canonical tool + subcommand + required flags match regardless of launcher.
  - In `command_paths()`, when `prog in tc.INTERPRETERS`, drop the argument immediately after `-c` or `-e` (and tokens starting with `-c=`/`-e=`).
  - Remove `and not Path(entry.pattern).name.startswith("task_")` at `L837` and `L3909`.
  - In `check_allowed()`, validate `(new)` entries with an **acyclic bottom-up fixed-point** (never letting an entry witness itself or two ungrounded siblings mutually witness each other): initialize `grounded_dirs` from `ancestor_new_files` (their directory prefixes and `/**` roots), then iterate `(new)` entries sorted by ascending path depth (`len(Path(norm).parts)`): an entry is grounded iff its `parent` or `parent.parent` exists on disk, OR `rel_parent`/`rel_grand` is in `ancestor_new_files`, OR `norm` is a descendant of any directory already in `grounded_dirs` (`norm == d or norm.startswith(d + "/") or tc.path_matches(d, norm)`). Whenever a `(new)` directory/package/glob claim (ending with `/**` or `/*`, or having no file suffix `Path(norm).suffix == ""`) is grounded, add its base directory (`norm.removesuffix("/**").removesuffix("/*").rstrip("/")`) to `grounded_dirs` so nested descendants like `packages/new_pkg/lib/src/core.py` pass once `packages/new_pkg` is grounded, while ungrounded sibling pairs like `deep/er/est/a` + `deep/er/est/b` and `deep/er/est/x.py` (`test_check_task_contract.py:234`) both fail; add both positive and mutual-sibling negative cases to V2; report each line from `tc.find_unparseable_allowed_bullets(text)` as a `FAIL` problem.
  - In `check_grounding()`, accept `path` when `any(tc.path_matches(p, path) or tc.path_matches(path, p) for p in created)`.
  - Implement `check_kit_script_cli_flags(check, stem, text, rows)` using `ast.parse` on resolved kit Python scripts to model the parser hierarchy (`root_opts`, `subparser_map[subcmd]`, `parents=[...]`, and automatic `{"-h", "--help"}`), checking options before the subcommand against `root_opts`, options after the subcommand against `subparser_map[subcmd] | {"-h", "--help"}` (stopping option scanning at `--` and ignoring placeholder tokens containing `<` or `>`), so cross-subcommand mistakes like `check_bdd_traceability.py tests ... --tasks foo.md` fail while `--help` passes.

## Definition of Done

- [x] `program_of` excludes POSIX shell builtins and directories while preserving tracked file resolution (V2, V3) — V2 exit 0, 19 passed; V3 exit 0, 78 passed
- [x] `_matches_python_cap` unwraps `uv run`, interpreter paths, and `python -m` cleanly (V2, V3) — V2 exit 0, 19 passed; V3 exit 0, 78 passed
- [x] `command_paths`, `check_allowed`, `check_grounding`, and evidence parsing skip `-c`/`-e` inline code, accept `task_*` evidence, include same-task `(new)` dirs, match `(new)` globs, and fail unparseable `Allowed files` bullets (V2, V3) — V2 exit 0, 19 passed; V3 exit 0, 78 passed
- [x] `check_bdd_traceability.py plan|tests` required flags and kit-script `--flag` options in Verification and Decisions prose are validated against real AST `argparse` definitions (V2, V3) — V2 exit 0, 19 passed; V3 exit 0, 78 passed
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (V4) — V4 exit 0, ruff/format/mypy clean on 3 files
- [x] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/rpcph-task-01.xml` (V5) — V5 exit 0, 19 passed, 0 failures in build/test-results/rpcph-task-01.xml

## Dependencies & Blockers

- Blocked by: None (Wave 1).

## References & Rollback

- Reference HLD: [readiness_packaging_and_contract_parser_hardening.md](../../epic/readiness_packaging_and_contract_parser_hardening/readiness_packaging_and_contract_parser_hardening.md)
