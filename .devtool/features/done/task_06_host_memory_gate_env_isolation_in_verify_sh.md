---
id: "task_06_host_memory_gate_env_isolation_in_verify_sh"
status: "done"
priority: "medium"
assignee: null
epic: "verification_and_ledger_hardening"
dueDate: null
created: "2026-12-16T03:30:00+07:00"
modified: "2026-12-15T21:38:03Z"
completedAt: "2026-12-15T21:38:03Z"
labels: ["quality_gate", "testing", "tooling", "concurrency"]
order: "a06"
review_tier: "full"
---

# Task 06: Per-Signal Hermetic Host-Gate Defaults, Subprocess Reaping, and Full verify.sh Row Warnings

Epic: [verification_and_ledger_hardening](../../epic/verification_and_ledger_hardening/verification_and_ledger_hardening.md)

## Requirement Analysis

Setting `D3NEXUS_HOST_MEMORY_GATE=4` alone while running `scripts/verify.sh` (`VERIFY_SH_ACTIVE=1`) or pytest currently disables the `hermetic` exemption for *both* host-gate signals in `_host_heavy_semaphore.py:resolve_host_load_gate` and silently re-enables `D3NEXUS_HOST_LOAD_MAX=1.0`, causing nested `verify_polyglot_registry.py` subprocesses inside `tests/test_gfhs_fast_path_and_runner.py` to block on CPU load and time out (`Observations 2419` and `2421`). In addition, `test_gfhs_fast_path_and_runner.py` pops `PYTEST_CURRENT_TEST` without zeroing `D3NEXUS_HOST_*` and lacks `try/finally` kill/wait reaping on `holder`, `p_poly`, and `p_web`; `tests/test_ohk_docs_and_acceptance.py` truncates failing suite lines when `verify.sh` fails; and task `RED`/`GREEN`/`REGRESSION` rows can invoke full `scripts/verify.sh` without a design-time warning. This task resolves all four items and carries `LCD-3`.

## Files

Allowed files:
- `skills/quality_check/resources/scripts/_host_heavy_semaphore.py`
- `skills/quality_check/references/gate4-speed-guide.md`
- `skills/dev-implementation/resources/scripts/check_task_contract.py`
- `skills/dev-implementation/resources/scripts/check_epic_readiness.py`
- `tests/test_gfhs_fast_path_and_runner.py` (amend) — zero D3NEXUS_HOST_* in heavy-slot queuing subprocesses and reap child processes in try/finally
- `tests/test_ohk_docs_and_acceptance.py` (amend) — surface failing verify.sh suite and section lines ahead of truncated stdout tail
- `tests/test_vlh_host_gate_and_contract_warn_integration.py` (new)

Read-only context:
- `.devtool/epic/verification_and_ledger_hardening/verification_and_ledger_hardening.md`
- `.devtool/epic/verification_and_ledger_hardening/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`
- `tests/test_ghc_load_gate.py`
- `tests/dtrp_support.py`
- `tests/pcb_support.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`, `d3nexus:doc_quality_check`, and `d3nexus:python-quality-check`.
- Evaluating `hermetic` defaults per signal (`max_load_ratio` defaults to `0.0` under `hermetic` unless `D3NEXUS_HOST_LOAD_MAX` is set; `memory_level` defaults to `0` under `hermetic` unless `D3NEXUS_HOST_MEMORY_GATE` is set) preserves `tests/test_ghc_load_gate.py::test_ghc_ar_01` unchanged while guaranteeing `D3NEXUS_HOST_MEMORY_GATE=4` never re-activates `D3NEXUS_HOST_LOAD_MAX=1.0` inside `scripts/verify.sh`.
- `LCD-3` (`SE-03`): AST-scoped detection of `subprocess.(run|Popen|call|check_call|check_output)` calls referencing `"scripts/verify.sh"` without `"--static-only"` and with `cwd` omitted or bound to `REPO_ROOT`/`KIT_ROOT` catches recursive full-repo `verify.sh` suites (`tests/test_ohk_docs_and_acceptance.py`) while emitting zero false warnings on suites that merely read `scripts/verify.sh` text or run `verify.sh` on a `tmp_path` mini-kit (`cwd=kit`).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/quality_check/resources/scripts/_host_heavy_semaphore.py` (533 lines): `resolve_host_load_gate` (`L196-L233`).
  - `skills/quality_check/references/gate4-speed-guide.md` (206 lines): `Host load gate and worktree tokens` (`L85-L96`).
  - `skills/dev-implementation/resources/scripts/check_task_contract.py` (3614 lines): `check_red_row_without_production_file` (`L3168-L3184`), `check_task` (`L3186-L3290`); new `check_full_verify_sh_rows`.
  - `skills/dev-implementation/resources/scripts/check_epic_readiness.py` (1232 lines): `check_preflight` (`L168-L190`).
  - `tests/test_gfhs_fast_path_and_runner.py` (1422 lines): `_run_gfhs_st_04_queued_polyglot_provider_refreshes_waiting_heartbeat` (`L849-L940`), `_run_gfhs_ar_02_web_peer_serialization_and_nested_reentrancy_no_deadlock` (`L1032-L1150`).
  - `tests/test_ohk_docs_and_acceptance.py` (422 lines): `_assert_verify_sh_passes` (`L364-L397`).
  - `tests/test_vlh_host_gate_and_contract_warn_integration.py` (new): unit and integration tests for per-signal hermetic defaults, contract/readiness `R1 WARN`, ambient `D3NEXUS_HOST_*` slot isolation, child reaping, and `FAIL`-line extraction.
- **Downstream Callers**: `tests/test_ghc_load_gate.py`, `tests/test_tsl_test_state_lock.py`, `tests/test_hwt_wait_telemetry.py`, `skills/dev-implementation/resources/scripts/test_check_task_contract.py`, `skills/dev-implementation/resources/scripts/test_check_epic_readiness.py`, `tests/test_pcb_readiness_r10_integration.py`.
- **Cross-Platform Bridges**: `check_task_contract.py --design` `stderr` warning prefix consumed by `check_epic_readiness.py`.
- **Target Coverage Threshold**: 100% branch coverage on per-signal `resolve_host_load_gate` combinations and `check_full_verify_sh_rows` positive/negative cases.

### BDD SCENARIOS

Covers: VLH-HP-05, VLH-EC-04, VLH-EC-05, VLH-ST-02, VLH-FR-03

```gherkin
Scenario: [VLH-HP-05] [Tier A - Unit] resolve_host_load_gate evaluates VERIFY_SH_ACTIVE=1 and PYTEST_CURRENT_TEST exemptions independently per signal
Given each hermetic environment marker {"VERIFY_SH_ACTIVE": "1"} and {"PYTEST_CURRENT_TEST": "tests/test_x.py::test_y (call)"}
When "_host_heavy_semaphore.resolve_host_load_gate" runs on the marker alone, on {**marker, "D3NEXUS_HOST_MEMORY_GATE": "4"}, and on {**marker, "D3NEXUS_HOST_LOAD_MAX": "1.25"}
Then for the marker alone it returns None
And for {**marker, "D3NEXUS_HOST_MEMORY_GATE": "4"} it returns a HostLoadGate with "max_load_ratio" equal to 0.0 and "memory_level" equal to 4
And for {**marker, "D3NEXUS_HOST_LOAD_MAX": "1.25"} it returns a HostLoadGate with "max_load_ratio" equal to 1.25 and "memory_level" equal to 0

Scenario: [VLH-EC-04] [Tier C - Integration] check_task_contract.py --design and check_epic_readiness.py warn on RED, GREEN, and REGRESSION rows invoking full scripts/verify.sh
Given a temporary design repository whose task "task_01_alpha.md" includes a REGRESSION row running "bash scripts/verify.sh --quiet" and whose task "task_02_beta.md" includes a REGRESSION row running "python3 -m pytest -q tests/test_full_verify_spawn.py" where "tests/test_full_verify_spawn.py" calls subprocess.run(["bash", "scripts/verify.sh", "--full"])
When "check_task_contract.py --design" and "check_epic_readiness.py demo" run on the repository
Then "check_task_contract.py --design" exits with code 0 and stderr contains warnings for both "task_01_alpha:V3" and "task_02_beta:V3" mentioning "scripts/verify.sh"
And "check_epic_readiness.py demo" exits with code 0 and stdout contains two "R1 WARN check_task_contract.py --design: warning:" lines and ends with "Result: 0 FAIL, 2 WARN — PASS"

Scenario: [VLH-EC-05] [Tier C - Integration] check_task_contract.py --design emits zero verify.sh warnings for --static-only, VERIFY_SH_ACTIVE=1, TIER-B rows, or read-only text assertions
Given a temporary design repository whose tasks run "bash scripts/verify.sh --static-only --quiet" in REGRESSION, "env VERIFY_SH_ACTIVE=1 python3 -m pytest -q tests/test_full_verify_spawn.py" in REGRESSION, "bash scripts/verify.sh --quiet" in TIER-B, and "python3 -m pytest -q tests/test_reads_verify_text.py" where "tests/test_reads_verify_text.py" only calls Path("scripts/verify.sh").read_text()
When "check_task_contract.py --design --json" runs on those tasks
Then it exits with code 0 and every entry in payload["warnings"] contains no "scripts/verify.sh" warning

Scenario: [VLH-ST-02] [Tier C - Integration] Heavy-slot queuing tests in test_gfhs_fast_path_and_runner.py pass under ambient D3NEXUS_HOST_LOAD_MAX and D3NEXUS_HOST_MEMORY_GATE pressure
Given an ambient environment with "D3NEXUS_HOST_LOAD_MAX=0.01", "D3NEXUS_HOST_MEMORY_GATE=2", and "D3NEXUS_HOST_LOAD_WAIT=1"
When "_run_gfhs_st_04_queued_polyglot_provider_refreshes_waiting_heartbeat" and "_run_gfhs_ar_02_web_peer_serialization_and_nested_reentrancy_no_deadlock" run inside a pytest tmp_path
Then both integration flows complete without TimeoutExpired or "host_busy" blockers and record strict slot serialization

Scenario: [VLH-FR-03] [Tier C - Integration] _assert_verify_sh_passes surfaces FAIL suite lines ahead of truncated stdout tails and slot helpers reap child processes on error
Given a synthetic CompletedProcess with returncode 1 whose stdout has "  FAIL [§23] tests/test_broken_suite.py (1.20s)" followed by 60 trailing non-FAIL log lines
When "test_ohk_docs_and_acceptance._assert_verify_sh_passes" runs with VERIFY_SH_ACTIVE unset
Then it raises AssertionError whose message contains "FAIL [§23] tests/test_broken_suite.py" before the 40-line tail
And when a heavy-slot peer wait raises an exception mid-flight, the cleanup helper terminates and reaps spawned child Popen handles so "poll()" is non-None
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vlh_host_gate_and_contract_warn_integration.py::test_vlh_hp_05_resolve_host_load_gate_evaluates_per_signal_hermetic_exemption` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vlh_host_gate_and_contract_warn_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ghc_load_gate.py tests/test_tsl_test_state_lock.py tests/test_hwt_wait_telemetry.py tests/test_gfhs_fast_path_and_runner.py skills/dev-implementation/resources/scripts/test_check_task_contract.py skills/dev-implementation/resources/scripts/test_check_epic_readiness.py tests/test_pcb_readiness_r10_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short --maxfail=3 tests/test_ohk_docs_and_acceptance.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff check skills/quality_check/resources/scripts/_host_heavy_semaphore.py skills/dev-implementation/resources/scripts/check_task_contract.py skills/dev-implementation/resources/scripts/check_epic_readiness.py tests/test_gfhs_fast_path_and_runner.py tests/test_ohk_docs_and_acceptance.py tests/test_vlh_host_gate_and_contract_warn_integration.py && ruff format --check tests/test_gfhs_fast_path_and_runner.py tests/test_ohk_docs_and_acceptance.py tests/test_vlh_host_gate_and_contract_warn_integration.py && mypy skills/quality_check/resources/scripts/_host_heavy_semaphore.py skills/dev-implementation/resources/scripts/check_task_contract.py skills/dev-implementation/resources/scripts/check_epic_readiness.py tests/test_gfhs_fast_path_and_runner.py tests/test_ohk_docs_and_acceptance.py tests/test_vlh_host_gate_and_contract_warn_integration.py --ignore-missing-imports --follow-imports=silent && python3 "$D3NEXUS_KIT/skills/doc_quality_check/resources/scripts/check_document.py" skills/quality_check/references/gate4-speed-guide.md` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/vlh-task-06.xml tests/test_vlh_host_gate_and_contract_warn_integration.py` | exit 0; results build/test-results/vlh-task-06.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`_host_heavy_semaphore.py`, `resolve_host_load_gate`, L196-L233)**:
  - Keep `if (active_env.get("D3NEXUS_HEAVY_SLOT_HELD_DIR") or "").strip(): return None`.
  - Compute `hermetic = active_env.get("VERIFY_SH_ACTIVE") == "1" or bool(active_env.get("PYTEST_CURRENT_TEST"))`.
  - Remove the joint `explicit` short-circuit. Instead compute `default_load_max = 0.0 if hermetic else DEFAULT_HOST_LOAD_MAX`, `max_ratio = _env_non_negative_float(active_env, "D3NEXUS_HOST_LOAD_MAX", default_load_max)`, and `memory_level = 0 if hermetic else DEFAULT_HOST_MEMORY_LEVEL` (overridden when `(active_env.get("D3NEXUS_HOST_MEMORY_GATE") or "").strip()` parses to an `int` in `_HOST_MEMORY_LEVELS`). When `max_ratio <= 0 and memory_level <= 0`, return `None`.
- **Source (`gate4-speed-guide.md`, L85-L96)**: update the sentence at `L85-L86` to state explicitly that under `VERIFY_SH_ACTIVE=1` or pytest, `D3NEXUS_HOST_LOAD_MAX` and `D3NEXUS_HOST_MEMORY_GATE` each default to off (`0`) independently unless that specific variable is set explicitly.
- **Amended test (`tests/test_gfhs_fast_path_and_runner.py`, L865-L940 & L1032-L1145)**:
  - Add `"D3NEXUS_HOST_LOAD_MAX": "0"` and `"D3NEXUS_HOST_MEMORY_GATE": "0"` to `env` (`L865`), `peer_env` (`L1032`), and `extra_env` (`L1141`).
  - Add a reusable helper `_reap_popen(*procs: subprocess.Popen[Any]) -> None` that checks `p.poll() is None`, calls `p.kill()`, and calls `p.wait(timeout=2.0)` (suppressing `subprocess.TimeoutExpired`), and invoke it in `finally:` blocks for `holder` (`L938-L940`) and `p_poly, p_web` (`L1058-L1069`) so `VLH-FR-03` can also test `_reap_popen` directly.
- **Amended test (`tests/test_ohk_docs_and_acceptance.py`, `_assert_verify_sh_passes`, L380-L388)**:
  - Extract `fail_lines = [ln for ln in proc.stdout.splitlines() if re.match(r"^\s*FAIL\b", ln)]`; format `fail_prefix = ("FAILING SUITES/SECTIONS:\n" + "\n".join(fail_lines) + "\n---\n") if fail_lines else ""` and include `{fail_prefix}{tail_out}` in the `proc.returncode == 0` assertion message.
- **New contract — `check_full_verify_sh_rows(check: Checker, stem: str, rows: Sequence[Any]) -> None` in `check_task_contract.py`**:
  - Called in `check_task` when `design and not allow_hist`. Do not reformat `check_task_contract.py` or `check_epic_readiness.py` with `ruff format`.
  - Inspect rows where `row.phase in ("RED", "GREEN", "REGRESSION")`. Split `row.command` with `registry._split_sequential_subcommands(row.command)`.
  - For each subcommand `sub`: strip leading `env` flags and `KEY=VALUE` assignments while recording whether `"VERIFY_SH_ACTIVE=1"` was set. If `"VERIFY_SH_ACTIVE=1"` was set, `continue`.
  - Direct check: normalize each token `tok` by stripping literal `"./"` prefixes with a `while clean_tok.startswith("./"): clean_tok = clean_tok.removeprefix("./")` loop; if `clean_tok == "scripts/verify.sh"` or `clean_tok.endswith("/scripts/verify.sh")` and `"--static-only"` is not in `sub`, append `f"warning: {stem}:{row.id}: {row.phase} row invokes full scripts/verify.sh without VERIFY_SH_ACTIVE=1; scope task checks to Allowed files or pass --static-only"` to `check.warnings` (at most once per row).
  - Indirect AST check: otherwise, for each token `tok` in `sub`, take `cand = tok.split("::", 1)[0]` and strip only literal `"./"` prefixes via `while cand.startswith("./"): cand = cand.removeprefix("./")` (never `.lstrip("./")`, so dot-prefixed directory names like `.hidden/test_x.py` remain intact); if `cand.endswith(".py")`, resolve `py_file = check.root / cand`; if `py_file.is_file()` and `_test_file_spawns_full_verify_sh(py_file)` is `True` (AST `subprocess.(run|Popen|call|check_call|check_output)` call containing a string constant with `"scripts/verify.sh"`, no string constant `"--static-only"`, and `cwd` keyword omitted or an `ast.Name` with `id in {"REPO_ROOT", "KIT_ROOT"}`), append `f"warning: {stem}:{row.id}: {row.phase} row runs {cand} which spawns full scripts/verify.sh without VERIFY_SH_ACTIVE=1"` to `check.warnings` (at most once per row).
- **New contract — `check_epic_readiness.py:check_preflight` (`L185-L189`)**:
  - Regardless of whether `res3.returncode` is `0` or non-zero, iterate `res3.stderr.splitlines()`: for each line stripped that starts with `"warning: "` and contains `"scripts/verify.sh"`, append `Finding("R1", "WARN", f"check_task_contract.py --design: {line.strip()}")`.

## Definition of Done

- [x] `resolve_host_load_gate` evaluates `VERIFY_SH_ACTIVE=1` and `PYTEST_CURRENT_TEST` exemptions independently per signal while keeping `test_ghc_load_gate.py` 100% green (V2, V3) — exit 0, 8 passed (V2) & 187 passed (V3)
- [x] `test_gfhs_fast_path_and_runner.py` slot-queuing flows pass under ambient `D3NEXUS_HOST_LOAD_MAX=0.01` / `D3NEXUS_HOST_MEMORY_GATE=2` and reap child processes in `finally:` blocks (V2, V3) — exit 0, 8 passed (V2) & 187 passed (V3)
- [x] `_assert_verify_sh_passes` prepends `FAIL` suite/section lines ahead of the 40-line stdout tail on failure (V2, V4) — exit 0, 8 passed (V2) & 6 passed (V4)
- [x] `check_task_contract.py --design` and `check_epic_readiness.py` (`R1 WARN`) warn on direct and indirect full `scripts/verify.sh` rows in `RED`/`GREEN`/`REGRESSION` and emit zero warnings for `--static-only`, `env VERIFY_SH_ACTIVE=1`, `TIER-B`, or read-only text tests (V2, V3) — exit 0, 8 passed (V2) & 187 passed (V3)
- [x] Lint, format, type, and `gate4-speed-guide.md` document checks pass across all Allowed files (V5) — exit 0, ruff + mypy + check_document clean
- [x] Assigned scenarios pass with a fresh JUnit XML report at `build/test-results/vlh-task-06.xml` (V6) — exit 0, 8 passed, 5/5 BDD covered

## Dependencies & Blockers

- None.

## References & Rollback

- Reference HLD: [verification_and_ledger_hardening.md](../../epic/verification_and_ledger_hardening/verification_and_ledger_hardening.md)
- Rollback: Revert `_host_heavy_semaphore.py`, `gate4-speed-guide.md`, `check_task_contract.py`, `check_epic_readiness.py`, `tests/test_gfhs_fast_path_and_runner.py`, and `tests/test_ohk_docs_and_acceptance.py`; delete `tests/test_vlh_host_gate_and_contract_warn_integration.py`.
