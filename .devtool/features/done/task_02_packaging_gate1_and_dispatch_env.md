---
id: "task_02_packaging_gate1_and_dispatch_env"
status: "done"
priority: "high"
assignee: null
epic: "readiness_packaging_and_contract_parser_hardening"
dueDate: null
created: "2026-12-21T20:45:00+07:00"
modified: "2026-12-21T15:58:55Z"
completedAt: "2026-12-21T15:58:55Z"
labels: ["feature", "packaging", "dispatch"]
order: "a02"
review_tier: "full"
---

# Task 02: Queued Packaging Symmetry, Gate 1 Filler Guard, and Dispatch Env/Role CLI

Epic: [readiness_packaging_and_contract_parser_hardening](../../epic/readiness_packaging_and_contract_parser_hardening/readiness_packaging_and_contract_parser_hardening.md)

## Requirement Analysis

Resolve five packaging, Gate 1 confirmation, and dispatch CLI/environment defects (`#2072`, `#2107`, `#2252`, `#2297`, `#2100`):

1. **Queued epic HLD status transition and post-write R7 check (`#2072`)**: In `skills/dev-implementation/resources/scripts/package_epic.py` (`L454-L470`, `L540-L680`), when `update_epic_status_to_packaged()` sees a current status starting with `Queued` (e.g. `Queued (backlog) — behind <epic>`), rewrite it to `Packaged (<today_iso>) — queued behind <epic>` (preserving the `behind <epic>` clause, or `Packaged (<today_iso>) — queued` when absent) while leaving task mirrors in `backlog`. Verify post-write R7 status consistency before returning from `package_epic()` so packaging fails closed instead of leaving an R7-broken state.
2. **Promote-step guidance for queued/backlog epics (`#2107`)**:
   - In `package_epic.py`, detect whether any task in the epic has `status: "backlog"`. When true, inject a `Queued: run promote first` guidance bullet (`sync_task_status.py check-prereqs`, `check-conflicts`, `promote`) into `handoff.md` (`render_initial_handoff` / `revise_handoff_text`); on `--revise` when no tasks remain `backlog`, strip the queued promote bullet.
   - In `scripts/resume_context.py` (`L3995-L4013`, `--emit-prompt implement`), inspect the epic's task files and prepend a promote precondition line (`sync_task_status.py check-prereqs`, `check-conflicts`, `promote`) when any task has `status: "backlog"`.
3. **Compound bare filler rejection in `validate_gate1_confirmation` (`#2252`)**: In `scripts/resume_context.py` (`L2096-L2133`), reject multi-word replies whose normalized tokens consist exclusively of bare filler words/bigrams (e.g. `"okay, continue"`, `"ok, go ahead"`, `"yes, proceed"`, `"ok, tiếp tục"`), while accepting explicit Gate 1 / spec approvals.
4. **Explicit `choices` and `help` on `dev_config.py` `--role` (`#2297`)**: In `scripts/dev_config.py` (`L3095`, `L3140`), add `choices=("orchestrator", "runner")` and `help="Caller governance role (default: orchestrator)"` to `--role` on both `dispatch` and `dispatch-wave`.
5. **Worker environment parity via `dev_config.py dispatch --print-env` (`#2100`)**: In `scripts/dev_config.py` (`L2315-L2420`, `L3085-L3130`), add `--print-env` and `--env-format` (`choices=("json", "shell")`, default `"json"`) to `dispatch`. When `--print-env` is passed, `--persona`, `--prompt-file`, and `--log` are optional (`--cwd` defaults to `Path.cwd()`), and `dispatch` outputs `_dispatch._isolate_launch_env(cwd, dict(os.environ))` cleanly and exits `0`.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/package_epic.py`
- `scripts/resume_context.py`
- `scripts/dev_config.py`
- `tests/test_rpcph_packaging_gate1_and_dispatch_env_integration.py` (new)

Read-only context:
- `.devtool/epic/readiness_packaging_and_contract_parser_hardening/readiness_packaging_and_contract_parser_hardening.md`
- `.devtool/epic/readiness_packaging_and_contract_parser_hardening/bdd_scenarios.md`
- `scripts/agy_dispatch.py`
- `tests/test_phase3_watchdog_se12_and_c7.py`
- `scripts/test_resume_context.py`
- `tests/test_urc_dev_config_cli.py`
- `tests/test_fpg_acceptance.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Reusing `_dispatch._isolate_launch_env(cwd, dict(os.environ))` directly in `dev_config.py dispatch --print-env` guarantees zero drift between design-time environment inspection and live worker dispatch.
- Keeping `package_epic.py`, `resume_context.py`, and `dev_config.py` disjoint from `task_contract.py` and `check_task_contract.py` lets Task 02 run in parallel with Task 01 in Wave 1.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/package_epic.py` (`770` lines): `render_initial_handoff` (`L263-L328`), `revise_handoff_text` (`L331-L451`), `update_epic_status_to_packaged` (`L454-L470`), `package_epic` (`L511-L700`), plus new `_epic_has_backlog_tasks` and new `_verify_packaged_hld_status`.
  - `scripts/resume_context.py` (`5406` lines): `_AMBIGUOUS_GATE1_BARE_REPLIES` (`L2096-L2115`), `validate_gate1_confirmation` (`L2118-L2133`), `emit_prompt` (`L3945-L4035`), plus new `_is_ambiguous_gate1_filler`.
  - `scripts/dev_config.py` (`3487` lines): `cmd_dispatch` (`L2315-L2415`), `main` (`L3085-L3155`), plus new `cmd_dispatch_print_env`.
- **Downstream Callers**: `tests/test_phase3_watchdog_se12_and_c7.py`, `scripts/test_resume_context.py`, `tests/test_urc_dev_config_cli.py`, `tests/test_fpg_acceptance.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: RPCPH-HP-02, RPCPH-EC-02, RPCPH-ST-02, RPCPH-AR-02, RPCPH-FR-02

```gherkin
Scenario: [RPCPH-HP-02] [Tier C - Integration] package_epic transitions Queued HLD status to Packaged so R7 passes and emits promote guidance for backlog tasks
Given a temporary git repository containing a valid epic whose HLD Status is "Queued (backlog) — behind alpha_epic" and whose task files carry status "backlog"
When "package_epic.py <epic_dir>" runs followed by "check_epic_readiness.py <epic_dir>" and "resume_context.py --emit-prompt implement --epic <slug>"
Then the HLD Status is updated to "Packaged (<YYYY-MM-DD>) — queued behind alpha_epic", "check_epic_readiness.py" exits 0 with "R7 PASS", "handoff.md" contains "sync_task_status.py promote", and "--emit-prompt implement" output contains "sync_task_status.py promote"

Scenario: [RPCPH-EC-02] [Tier C - Integration] dev_config.py dispatch --role exposes choices and help, and --print-env supports both json and shell formats
Given CLI invocations "dev_config.py dispatch --help", "dev_config.py dispatch-wave --help", "dev_config.py dispatch --print-env --cwd <repo>", and "dev_config.py dispatch --print-env --env-format shell --cwd <repo>"
When each command executes
Then both "--help" outputs show "{orchestrator,runner}" and "Caller governance role", "--print-env" JSON output decodes to a dict containing "CARGO_BUILD_JOBS" and "RUST_TEST_THREADS", and "--env-format shell" emits shell-escaped "export KEY=VALUE" lines

Scenario: [RPCPH-ST-02] [Tier C - Integration] package_epic --revise drops queued promote guidance once backlog tasks are promoted to todo
Given a packaged queued epic whose "handoff.md" contains the "Queued: run promote first" guidance while tasks are "backlog"
When all epic tasks are updated to status "todo" and "package_epic.py <epic_dir> --revise --reason 'Promoted to todo'" runs
Then the revised "handoff.md" records the revision entry and no longer contains the queued promote warning, and "--emit-prompt implement" omits the promote precondition step

Scenario: [RPCPH-AR-02] [Tier C - Integration] dev_config.py dispatch --print-env matches agy_dispatch._isolate_launch_env identically
Given the repository root as "--cwd"
When "dev_config.py dispatch --print-env --cwd <root>" output JSON is compared against "agy_dispatch._isolate_launch_env(root, dict(os.environ))"
Then the worker-injected keys ("CARGO_BUILD_JOBS", "RUST_TEST_THREADS", "NEXTEST_TEST_THREADS", "D3NEXUS_KIT", "PAGER", "GIT_PAGER") match identically

Scenario: [RPCPH-FR-02] [Tier C - Integration] validate_gate1_confirmation rejects compound bare filler replies and dev_config.py dispatch rejects invalid --role values
Given compound filler inputs "okay, continue", "ok, go ahead", "yes, proceed", and "ok, tiếp tục", and CLI invocation "dev_config.py dispatch --role stage4-verifier ..."
When "resume_context.validate_gate1_confirmation()" and "dev_config.py" argparse evaluate them
Then every compound filler returns "(False, 'AMBIGUOUS_GATE1_CONFIRMATION...')" and "dev_config.py dispatch --role stage4-verifier" exits 2 citing invalid choice from "('orchestrator', 'runner')"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rpcph_packaging_gate1_and_dispatch_env_integration.py::test_rpcph_hp_02_queued_packaging_and_promote_guidance` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rpcph_packaging_gate1_and_dispatch_env_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_phase3_watchdog_se12_and_c7.py scripts/test_resume_context.py tests/test_urc_dev_config_cli.py tests/test_fpg_acceptance.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/package_epic.py scripts/resume_context.py scripts/dev_config.py tests/test_rpcph_packaging_gate1_and_dispatch_env_integration.py && ruff format --check skills/dev-implementation/resources/scripts/package_epic.py scripts/resume_context.py scripts/dev_config.py tests/test_rpcph_packaging_gate1_and_dispatch_env_integration.py && mypy skills/dev-implementation/resources/scripts/package_epic.py scripts/resume_context.py scripts/dev_config.py tests/test_rpcph_packaging_gate1_and_dispatch_env_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/rpcph-task-02.xml tests/test_rpcph_packaging_gate1_and_dispatch_env_integration.py` | exit 0; results build/test-results/rpcph-task-02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-implementation/resources/scripts/package_epic.py:454-470, 511-700`)**:
  - In `update_epic_status_to_packaged()`, handle `cur_status.lower().startswith("queued")`: extract optional `behind <epic>` suffix via `re.search(r"\bbehind\s+(.+)$", cur_status, re.IGNORECASE)` and write `Packaged ({today_iso}) — queued behind {suffix}` (or `Packaged ({today_iso}) — queued` when no suffix). Keep `packaged`, `in progress`, `done` unchanged.
  - Add `_verify_packaged_hld_status(root, epic_dir)` called in `package_epic()` after writing `handoff.md` and **before** `_state_envelope.clear_pending_decision` / `update_epic_heartbeat`; snapshot prior HLD content and prior `handoff.md` content (or absence) before mutating either file, and in an `except Exception:` block restore the prior HLD and restore/unlink `handoff.md` before re-raising `RuntimeError` so a failed run leaves the repository clean for retry.
  - Add `_epic_has_backlog_tasks(epic_path) -> bool`; when true, inject the queued promote note (`Queued: run promote first — run sync_task_status.py check-prereqs, check-conflicts, and sync_task_status.py promote <epic_dir> before Gate 3`) into `handoff.md`, and remove that note on `--revise` when `_epic_has_backlog_tasks(epic_path)` is false.
- **Source (`scripts/resume_context.py:2096-2133, 3945-4035`)**:
  - In `validate_gate1_confirmation()`, replace punctuation with a space (`re.sub(r"[.!?,;:]+", " ", candidate.strip().lower())`) before collapsing whitespace so `"okay,continue"` becomes `"okay continue"` and `"ok;go ahead"` becomes `"ok go ahead"`, then run `_is_ambiguous_gate1_filler(cleaned: str) -> bool` checking exact membership in `_AMBIGUOUS_GATE1_BARE_REPLIES` AND checking whether greedily consuming allowed filler bigrams (`"go ahead"`, `"tiếp tục"`, `"tiep tuc"`) and filler single words (`_AMBIGUOUS_GATE1_BARE_REPLIES` plus `"please"`, `"pls"`, `"vâng"`, `"vang"`, `"được"`, `"duoc"`, `"rồi"`, `"roi"`) covers all words of `cleaned`.
  - In `emit_prompt` (`mode == "implement"`), if `.devtool/epic/<target_dir>/task_*.md` contains any `status: "backlog"` task, include a promote precondition step naming `sync_task_status.py check-prereqs`, `check-conflicts`, and `sync_task_status.py promote <target_dir>`.
- **Source (`scripts/dev_config.py:2315-2415, 3085-3155`)**:
  - Add `choices=("orchestrator", "runner")` and `help="Caller governance role (default: orchestrator)"` to `--role` on both `p_disp` (`L3095`) and `p_wave` (`L3140`).
  - Add `--print-env` (`action="store_true"`) and `--env-format` (`choices=("json", "shell")`, `default="json"`) to `p_disp`; change `--persona`, `--prompt-file`, `--cwd`, `--log` to `required=False` at argparse level and validate they are provided unless `args.print_env` is True (when `--print-env` is True, default `cwd` to `Path.cwd()`). Call `_dispatch._isolate_launch_env(cwd, dict(os.environ))` and emit sorted JSON or `export KEY=shlex.quote(VALUE)` lines.

## Definition of Done

- [x] `package_epic.py` transitions `Queued` HLD status to `Packaged (<date>) — queued ...`, validates R7 post-write, and injects/removes promote guidance according to `backlog` task status (V2, V3) — V2 exit 0, 26 passed; V3 exit 0, 57 passed
- [x] `resume_context.py` rejects compound bare filler replies in `validate_gate1_confirmation` and emits `promote` guidance in `--emit-prompt implement` for `backlog` epics (V2, V3) — V2 exit 0, 26 passed; V3 exit 0, 57 passed
- [x] `dev_config.py` exposes `--role` `choices=("orchestrator", "runner")` + `help` on `dispatch` and `dispatch-wave` and supports `dispatch --print-env` in `json` and `shell` formats matching `_isolate_launch_env` (V2, V3) — V2 exit 0, 26 passed; V3 exit 0, 57 passed
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (V4) — V4 exit 0 (ruff check, ruff format --check, mypy: no issues in 4 files)
- [x] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/rpcph-task-02.xml` (V5) — V5 exit 0, 26 passed, build/test-results/rpcph-task-02.xml written

## Dependencies & Blockers

- Blocked by: None (Wave 1).

## References & Rollback

- Reference HLD: [readiness_packaging_and_contract_parser_hardening.md](../../epic/readiness_packaging_and_contract_parser_hardening/readiness_packaging_and_contract_parser_hardening.md)
