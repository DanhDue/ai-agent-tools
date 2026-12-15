---
id: "task_05_audit_load_bearing_section"
status: "done"
priority: "high"
assignee: null
epic: "project_charter_backpressure"
dueDate: null
created: "2026-12-14T16:30:00+07:00"
modified: "2026-12-15T11:21:00Z"
completedAt: "2026-12-15T11:21:00Z"
labels: ["quality_gate", "audit", "charter"]
order: "a05"
review_tier: "full"
---

# Task 05: Audit: the Load-Bearing Paths Section, the Reason Code and the Receipt Key

Epic: [project_charter_backpressure](../../epic/project_charter_backpressure/project_charter_backpressure.md)

## Requirement Analysis

Gate 5 cannot tell Role 1.0 that an epic changed a path the repository calls dangerous. This task makes the audit list every changed load-bearing path, raise the reason code `load-bearing-path`, and record the paths in the audit receipt. The audit result and the exit code never change because of the section. This task carries LCD-3: the section and the receipt key are added where no existing test is assumed to look.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `tests/test_pcb_audit_load_bearing_integration.py` (new)

Read-only context:
- `.devtool/epic/project_charter_backpressure/project_charter_backpressure.md`
- `.devtool/epic/project_charter_backpressure/bdd_scenarios.md`
- `scripts/project_charter.py` (new)
- `skills/dev-implementation/resources/scripts/design_risks.py`
- `skills/dev-implementation/resources/scripts/critic_review.py`
- `skills/dev-implementation/resources/scripts/test_audit_epic.py`
- `tests/pcb_support.py` (new)
- `tests/dtrp_support.py`
- `tests/vint_support.py`
- `tests/test_vint_audit_and_flag_integration.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The section routes attention; it does not gate. Like the critic section it can never fail a mechanical audit.
- The section is added in `main`, not in `build_audit`: `tests/test_vint_audit_and_flag_integration.py` pins the nine section names and the reasons that `build_audit` returns.
- The charter is read at the merge base and at `HEAD`, so an epic cannot remove a glob and then change the path unseen.
- The code is placed before the critic code (erratum SE-01) so that the audit line and the runner's line, which appends the critic code itself, agree.
- LCD-3: no existing test is assumed to depend on `Critic` directly following `Gate 5 items`, or on the exact key set of `epic_audit.json`. If a REGRESSION row shows otherwise, stop and report; do not edit that test.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/audit_epic.py` (544 lines): `show` (L80-L84), `load_commits` (L107-L113), `audit_critic` (L465-L476), `write_audit_receipt` (L479-L489), `main` (L492-L540); new `audit_load_bearing`.
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_audit_epic.py`, `tests/test_vint_audit_and_flag_integration.py`, `tests/test_vint_e2e_acceptance.py`, `tests/test_vint_runner_fixtures.py`, `tests/test_vint_reports_and_briefs_integration.py`, `tests/test_g4t_pre_review_gate.py`, `tests/test_task_contract_ergonomics_e2e.py`, `tests/test_gfhs_end_to_end_acceptance.py`, `tests/test_fpg_english_only_and_ownership.py`, `tests/test_phase2a_validator_parity.py`, `tests/test_dtrp_audit_critic_integration.py`, `tests/test_dtrp_e2e_acceptance.py`, `tests/test_dtrp_runner_critic_and_reports_integration.py`; `run_external_review.py` reads the `###` sections generically.
- **Cross-Platform Bridges**: the audit's standard output, quoted in Gate 4 and Gate 5 briefs; `build/quality/epic_audit.json`, whose `reasons` and `load_bearing` the lifecycle runner reads (Task 08).
- **Target Coverage Threshold**: the section, the code, the receipt key and the unchanged result have a test with a charter on both sides, on one side and on neither.

### BDD SCENARIOS

Covers: PCB-HP-04, PCB-EC-06, PCB-EC-07, PCB-EC-12, PCB-ST-08, PCB-AR-02, PCB-AR-03, PCB-AR-04, PCB-FR-02

```gherkin
Scenario: [PCB-HP-04] [Tier C - Integration] The audit lists a changed load-bearing path and raises the reason code
Given the audit fixture epic with the oss charter, whose task changed "src/pay/ledger.py"
When "audit_epic.py --epic-dir demo --base main --critic-not-due" runs
Then it exits with code 0 and prints "Result: PASS"
And the "Load-bearing paths" section holds one item that ends with " src/pay/ledger.py" and begins with the short SHA of the commit that changed it
And stdout contains the line "HUMAN_READ_REQUIRED: yes reasons=load-bearing-path"
And "build/quality/epic_audit.json" has "reasons" equal to ["load-bearing-path"] and "load_bearing" equal to ["src/pay/ledger.py"]

Scenario: [PCB-EC-06] [Tier C - Integration] Removing a glob inside the epic does not hide the change
Given the audit fixture epic with the oss charter on "main", whose task changed the charter so that "load_bearing_paths" no longer holds "src/pay/**" and changed "src/pay/ledger.py"
When "audit_epic.py --epic-dir demo --base main --critic-not-due" runs
Then the "Load-bearing paths" section holds an item ending with " .agents/config/charter.json" and an item ending with " src/pay/ledger.py"
And "build/quality/epic_audit.json" has "load_bearing" equal to [".agents/config/charter.json", "src/pay/ledger.py"]

Scenario: [PCB-EC-07] [Tier C - Integration] Without a charter the audit says so and adds no code
Given the audit fixture epic with no charter on "main" or on the epic branch, whose task changed "src/pay/ledger.py"
When "audit_epic.py --epic-dir demo --base main --critic-not-due" runs
Then the "Load-bearing paths" section holds exactly the item "charter absent"
And stdout contains "HUMAN_READ_REQUIRED: no reasons=none" and "build/quality/epic_audit.json" has "load_bearing" equal to []

Scenario: [PCB-EC-12] [Tier C - Integration] A load-bearing change made in a merge resolution is still listed
Given the audit fixture epic with the oss charter, where "scripts/verify.sh" was changed only in the resolution of a merge commit on the epic branch
When "audit_epic.py --epic-dir demo --base main --critic-not-due" runs
Then the "Load-bearing paths" section holds the item "(merge) scripts/verify.sh" and the "HUMAN_READ_REQUIRED:" line names "load-bearing-path"

Scenario: [PCB-ST-08] [Tier C - Integration] An epic may repair a broken charter
Given the audit fixture epic whose charter on "main" is the text "not json" and whose task replaced it with the oss charter
When "audit_epic.py --epic-dir demo --base main --critic-not-due" runs
Then it exits with code 0, the "Load-bearing paths" section holds an item ending with " .agents/config/charter.json" and the "HUMAN_READ_REQUIRED:" line names "load-bearing-path"
When a task instead deletes that broken charter on the epic branch
Then it exits with code 0, the "Load-bearing paths" section holds an item ending with " .agents/config/charter.json", "build/quality/epic_audit.json" has "load_bearing" equal to [".agents/config/charter.json"], and the "HUMAN_READ_REQUIRED:" line names "load-bearing-path"

Scenario: [PCB-AR-02] [Tier C - Integration] The load-bearing section changes neither the result nor the exit code, and needs no critic
Given the audit fixture epic with the oss charter and a passing audit
When "audit_epic.py --epic-dir demo --base main --critic-not-due" runs once with a task that changed "src/pay/ledger.py" and once with a task that changed only "src/calc.py"
Then both runs exit with the same code and print the same "Result:" line
And the same holds when the quality registry sets "verification_integrity" to "report"
And the first run prints "load-bearing-path" although no critic record exists

Scenario: [PCB-AR-03] [Tier C - Integration] The new code follows the integrity codes and precedes the critic code
Given the audit fixture epic with the oss charter, whose task changed "src/pay/ledger.py" and a protected path outside ".devtool/", with no critic record
When "audit_epic.py --epic-dir demo --base main" runs
Then stdout contains the line "HUMAN_READ_REQUIRED: yes reasons=protected-paths-changed,load-bearing-path,critic-missing"
And the "###" headings appear in the order "Gate 5 items", "Load-bearing paths", "Critic"

Scenario: [PCB-AR-04] [Tier C - Integration] The negative proof keeps treating a declared document as documentation
Given the audit fixture epic with the oss charter, whose task changed only "skills/demo/SKILL.md", and a proof receipt whose row for that task is "EXEMPT" and whose revert set holds "skills/demo/SKILL.md"
When "audit_epic.py --epic-dir demo --base main --critic-not-due" runs
Then the "HUMAN_READ_REQUIRED:" line does not name "unproven-production-change"

Scenario: [PCB-FR-02] [Tier C - Integration] An invalid charter at HEAD stops the audit
Given the audit fixture epic with the oss charter on "main", whose task replaced the charter with the text "not json"
When "audit_epic.py --epic-dir demo --base main --critic-not-due" runs
Then it exits with code 2, stderr contains "error: charter: charter is not valid JSON" and stdout holds no "Result:" line
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_audit_load_bearing_integration.py::test_pcb_hp_04_the_audit_lists_a_changed_load_bearing_path_and_raises_the_reason_code` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_audit_load_bearing_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_audit_epic.py tests/test_vint_audit_and_flag_integration.py tests/test_vint_e2e_acceptance.py tests/test_vint_runner_fixtures.py tests/test_vint_reports_and_briefs_integration.py tests/test_g4t_pre_review_gate.py tests/test_task_contract_ergonomics_e2e.py tests/test_gfhs_end_to_end_acceptance.py tests/test_fpg_english_only_and_ownership.py tests/test_phase2a_validator_parity.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_audit_critic_integration.py tests/test_dtrp_e2e_acceptance.py tests/test_dtrp_runner_critic_and_reports_integration.py tests/test_tto_external_review.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/audit_epic.py tests/test_pcb_audit_load_bearing_integration.py && ruff format --check tests/test_pcb_audit_load_bearing_integration.py && mypy skills/dev-implementation/resources/scripts/audit_epic.py tests/test_pcb_audit_load_bearing_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/pcb-task-05.xml tests/test_pcb_audit_load_bearing_integration.py` | exit 0; results build/test-results/pcb-task-05.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`audit_epic.py`)**: `main` resolves the base commit, calls `build_audit(root, epic_dir, base, require_proof=...)` which returns `(sections, failed, reasons)`, then `audit_critic(root, epic_dir, base, due=...)` which returns `(items, code)`; both calls sit in a `try` whose `except ContractError` prints `error: <message>` on standard error and returns 2. It then appends `("Critic", critic_items)` to the sections and the critic code to the reasons, prints each section as `### <name>` followed by `- <item>` lines or `None`, prints `Result:`, `HUMAN_READ_REQUIRED: <yes|no> reasons=<codes|none>` and `EPIC_AUDIT:`, and calls `write_audit_receipt(root, args.epic_dir, failed, reasons, args.require_proof)`. `load_commits(root, base)` returns commits with `.short`, `.sha` and `.paths`. The file is written at a 120-column width and does not pass `ruff format --check` at HEAD; do not reformat it.
- **Source (pinned behaviour)**: `build_audit`, `build_report` and `human_read_reasons` keep their signatures and return values.
- **New contract — `audit_load_bearing(root: Path, merge_base: str, commits: list[Commit]) -> tuple[list[str], list[str]]`**: load the module through `design_risks.project_charter_module()`, imported inside the function as `audit_critic` imports `critic_review`. `head = load_charter(root, "HEAD")`; a `CharterError` there raises `ContractError(f"charter: {error}")`. Load the base charter while keeping file presence separate from parsing: `base = load_charter(root, merge_base)` with `base_exists = base is not None`; on `CharterError` set `base = None` and set `base_exists = True` when `git -C <root> cat-file -e <merge_base>:.agents/config/charter.json` exits 0 (else `False`). Return `(["charter absent"], [])` only when `head is None and not base_exists`. Otherwise a path is listed when `is_load_bearing(path, head)` or `is_load_bearing(path, base)` is true, or when the path equals `CHARTER_PATH` (so deleting an invalid base charter still lists `.agents/config/charter.json` and raises `load-bearing-path`). Items are `f"{commit.short} {path}"` for each commit in the order of `commits` and each of its paths in sorted order; the second value is the sorted, unique list of the paths. Then take `git diff --name-only --no-renames <merge_base> HEAD`: every path of it that is load-bearing by the same test and that no commit item names, as after a merge resolution (`load_commits` reads `git diff-tree` without `-m`), adds the item `(merge) <path>`, after the commit items and in sorted order, and joins the path list.
- **New contract — `main`**: compute the merge base as `audit_critic` does, call `audit_load_bearing` after `build_audit` and before `audit_critic`, inside the same `try`. The printed sections are those of `build_audit`, then `("Load-bearing paths", items)`, then `("Critic", critic_items)`. The reasons are those of `build_audit`, then `load-bearing-path` when the path list is not empty, then the critic code. `failed`, `Result:`, the `EPIC_AUDIT:` result and the exit code come from `build_audit` alone.
- **New contract — `write_audit_receipt`**: add the keyword-only parameter `load_bearing: Sequence[str] = ()` and write `"load_bearing": list(load_bearing)` into the receipt. `main` passes the path list.
- **Decision — fixtures**: `pcb_support.audit_epic(tmp_path, main_charter=..., files={...})` and `pcb_support.run_audit(epic, "--critic-not-due")`. A value of `files` may be the new charter text (or `None` to delete the file) under `.agents/config/charter.json`. For PCB-AR-03 the task also changes a path that the fixture HLD protects and that is in its `Allowed files`, so the audit passes and prints `protected-paths-changed`. For PCB-AR-04 write the proof receipt with `vint_support.write_proof_receipt(epic.worktree, rows=[{"task": "task_01_demo", "status": "EXEMPT"}], revert_set=["skills/demo/SKILL.md"])`; if the receipt reader requires further row fields, take them from `tests/test_vint_audit_and_flag_integration.py`. For the `report` mode of PCB-AR-02 pass `registry={..., "verification_integrity": "report"}` as the `dtrp` audit tests do.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_pcb_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[PCB-EC-04] [Tier C - Integration]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies and give read-only git fixtures module scope.

## Definition of Done

- [x] A changed load-bearing path is listed with its commit, raises `load-bearing-path` and is written to the receipt key `load_bearing` (V2) — PASS (`11 passed in 10.68s`, exit 0)
- [x] A glob removed inside the epic still lists the path, and the charter change is listed; a path changed only in a merge resolution is listed as `(merge) <path>` (V2) — PASS (`11 passed in 10.68s`, exit 0)
- [x] With no charter on either side the section holds `charter absent`, no code is added and the key is an empty list (V2) — PASS (`11 passed in 10.68s`, exit 0)
- [x] A charter that is invalid at the merge base is used safely on repair and still reported as load-bearing when deleted at `HEAD`; a charter invalid at `HEAD` exits 2 with `error: charter: ...` (V2) — PASS (`11 passed in 10.68s`, exit 0)
- [x] The exit code and the `Result:` line do not depend on the section, in `enforce` and in `report` mode, and the code needs no critic record (V2) — PASS (`11 passed in 10.68s`, exit 0)
- [x] The reasons print as integrity codes, then `load-bearing-path`, then the critic code, and the headings as `Gate 5 items`, `Load-bearing paths`, `Critic` (V2) — PASS (`11 passed in 10.68s`, exit 0)
- [x] A declared document in an `EXEMPT` task does not raise `unproven-production-change` (V2) — PASS (`11 passed in 10.68s`, exit 0)
- [x] Every existing audit suite passes unchanged (V3, V4) — PASS (V3: `236 passed, 10 subtests passed`, exit 0; V4: `44 passed`, exit 0)
- [x] Lint and type checks pass on both files and the format check passes on the test file (V5) — PASS (`ruff check`, `ruff format --check`, `mypy` all exit 0)
- [x] The assigned scenarios pass with a fresh JUnit report (V6) — PASS (`11 passed`, fresh `build/test-results/pcb-task-05.xml`, exit 0)

## Dependencies & Blockers

- Blocked by [Task 01](task_01_charter_module.md).

## References & Rollback

- Reference HLD: [project_charter_backpressure.md](../../epic/project_charter_backpressure/project_charter_backpressure.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/audit_epic.py`; delete `tests/test_pcb_audit_load_bearing_integration.py`.
