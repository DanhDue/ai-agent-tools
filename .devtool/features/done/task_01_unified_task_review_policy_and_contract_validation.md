---
id: "task_01_unified_task_review_policy_and_contract_validation"
status: "done"
priority: "high"
assignee: null
epic: "lean_factory_workflow_hardening"
dueDate: null
created: "2026-12-16T17:50:00+07:00"
modified: "2026-12-16T14:05:22Z"
completedAt: "2026-12-16T14:05:22Z"
labels: ["architecture", "contract", "review"]
order: "a01"
review_tier: "full"
---

# Task 01: Centralize Selective Task-Reviewer Policy and Enforce review_tier Contract Validation

Epic: [lean_factory_workflow_hardening](../../epic/lean_factory_workflow_hardening/lean_factory_workflow_hardening.md)

## Requirement Analysis

Selective `task-reviewer` gating currently drifts across `dev-designer` (six labels), `lifecycle_runner.py` (four labels), and `resume_context.py` (`"standard|full"`), `check_task_contract.py` does not validate `review_tier` frontmatter values, and `> 2 non-test modules` counts ordinary `.md` documentation files outside `charter.behaviour_doc_paths`, triggering redundant LLM task reviews (`Obs 2392`). This task creates `scripts/_task_review_policy.py` as the single standard-library source of truth (`LCD-1`), enforces frontmatter `review_tier` validation in `skills/dev-implementation/resources/scripts/check_task_contract.py`, and provides the live-store `tmp_path` isolation sentinel (`LFWH-AR-01`).

## Files

Allowed files:
- `scripts/_task_review_policy.py` (new)
- `skills/dev-implementation/resources/scripts/check_task_contract.py`
- `tests/test_lfwh_task_review_policy_integration.py` (new)

Read-only context:
- `.devtool/epic/lean_factory_workflow_hardening/lean_factory_workflow_hardening.md`
- `.devtool/epic/lean_factory_workflow_hardening/bdd_scenarios.md`
- `scripts/project_charter.py`
- `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`
- `skills/dev-implementation/resources/scripts/test_check_task_contract.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Placing `_task_review_policy.py` under `scripts/` allows both `scripts/resume_context.py` and `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` / `check_task_contract.py` to import one canonical stdlib module without circular dependencies.
- Delegating production-module classification to `project_charter.is_production_path` (`LCD-1`) reuses the tested `behaviour_doc_paths` classifier so ordinary `README.md` / `CHANGELOG.md` updates stop inflating `> 2 non-test modules` while `skills/**/*.md` and `rules/**/*.md` continue counting whenever declared in `charter.json`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/_task_review_policy.py` (new): `ALLOWED_REVIEW_TIERS`, `HIGH_RISK_LABELS`, `validate_review_tier`, `coerce_review_tier`, `count_non_test_production_modules`, `needs_task_review`.
  - `skills/dev-implementation/resources/scripts/check_task_contract.py` (`3861` lines): `STATUS` frontmatter regex area (`L69-L76`), frontmatter extraction helper (`L285-L315`, `L500-L515`), and `check_task` (`L3432-L3495`).
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_check_task_contract.py`, `tests/test_pcb_readiness_r10_integration.py`, `tests/test_pcb_classifier_integration.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 90% branch coverage across `scripts/_task_review_policy.py` and frontmatter `review_tier` validation in `check_task_contract.py`.

### BDD SCENARIOS

Covers: LFWH-HP-01, LFWH-EC-01, LFWH-AR-01, LFWH-FR-01

```gherkin
Scenario: [LFWH-HP-01] [Tier C - Integration] Unified task-review policy gates on 4 high-risk labels and >2 production modules while excluding ordinary Markdown docs
Given a git repository with no charter or with a charter whose "behaviour_doc_paths" is ["skills/**/*.md"]
When "needs_task_review" evaluates a "standard" task modifying ["scripts/a.py", "scripts/b.py", "README.md", "CHANGELOG.md"] with labels ["cli", "acceptance"]
Then "count_non_test_production_modules" returns ["scripts/a.py", "scripts/b.py"] and "needs_task_review" returns False
When "needs_task_review" evaluates a "standard" task modifying ["scripts/a.py"] with label "security" or modifying ["scripts/a.py", "scripts/b.py", "skills/dev-config/SKILL.md"] under that charter
Then "needs_task_review" returns True in both cases

Scenario: [LFWH-EC-01] [Tier C - Integration] Explicit review_tier skip suppresses routine count/label review unless deviations_from_task is non-empty while runtime coercion handles empty or legacy values without raising
Given a task with "review_tier" equal to "skip", labels ["architecture"], and 4 changed Python modules
When "needs_task_review" runs with empty "deviations_from_task" versus with "deviations_from_task" equal to ["changed CLI flag fallback"], and with "review_tier" equal to "" or "#not-comment" and labels ["#keep"]
Then "needs_task_review" returns False when "deviations_from_task" is empty, True when "deviations_from_task" is non-empty, and False without raising ValueError on "" or "#not-comment"
And "check_task_contract.py" accepts tasks with omitted "review_tier" (defaulting to "standard") as well as "full", "standard", and "skip" (emitting a non-blocking warning when "skip" is paired with a high-risk label)

Scenario: [LFWH-AR-01] [Tier C - Integration] Temporary fixtures stay strictly inside tmp_path and behaviour_doc_paths alters module counting deterministically
Given a pytest "tmp_path" environment overriding "HOME" and "REAL_HOME" and two repositories (Repo A with no charter; Repo B with "behaviour_doc_paths": ["skills/**/*.md", "rules/**/*.md"])
When "count_non_test_production_modules" evaluates ["scripts/x.py", "skills/a/SKILL.md", "rules/r.md", "skills/a/SKILL.vi.md", ".devtool/epic/e/e.md"] in Repo A and Repo B
Then all resolved paths remain strictly inside "tmp_path", Repo A returns ["scripts/x.py"], and Repo B returns ["scripts/x.py", "skills/a/SKILL.md", "rules/r.md"] (never counting "*.vi.md" or ".devtool/**")

Scenario: [LFWH-FR-01] [Tier C - Integration] check_task_contract.py rejects invalid review_tier values in task frontmatter with exit code 1
Given a task markdown contract whose YAML frontmatter declares 'review_tier: "urgent"' (or an empty 'review_tier: ""')
When "check_task_contract.py --design --hld <hld> --tasks <task>" runs
Then the command exits with code 1 and stdout reports "<task_stem>:frontmatter: review_tier" naming the allowed values "full, standard, skip"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lfwh_task_review_policy_integration.py::test_lfwh_hp_01_unified_task_review_policy_labels_and_doc_exclusion` | exit 1; contains "ModuleNotFoundError" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lfwh_task_review_policy_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_check_task_contract.py tests/test_pcb_readiness_r10_integration.py tests/test_pcb_classifier_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/_task_review_policy.py skills/dev-implementation/resources/scripts/check_task_contract.py tests/test_lfwh_task_review_policy_integration.py && ruff format --check scripts/_task_review_policy.py tests/test_lfwh_task_review_policy_integration.py && mypy scripts/_task_review_policy.py skills/dev-implementation/resources/scripts/check_task_contract.py tests/test_lfwh_task_review_policy_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/lfwh-task-01.xml tests/test_lfwh_task_review_policy_integration.py` | exit 0; results build/test-results/lfwh-task-01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/project_charter.py`, `L185-L197`, and `skills/dev-implementation/resources/scripts/check_task_contract.py`, `L70`, `L3432`)**: `project_charter.is_production_path(path, charter, is_test)` excludes `.devtool/**`, `*.vi.md`, test paths, and `DOC_SUFFIXES` unless matched by `charter.behaviour_doc_paths`. `check_task_contract.py` parses frontmatter via `text.split("\n---", 1)[0]` when `text.startswith("---\n")`.
- **New contract — `scripts/_task_review_policy.py` (`LCD-1`)**:
  - **RED phase import rule**: In `tests/test_lfwh_task_review_policy_integration.py`, import `_task_review_policy` inside each test function body (function-local import, not module top-level) so `V1` (`RED`) fails inside the test with pytest exit code `1` and `"ModuleNotFoundError"` rather than collection exit code `4`.
  - `ALLOWED_REVIEW_TIERS: tuple[str, ...] = ("full", "standard", "skip")`.
  - `HIGH_RISK_LABELS: frozenset[str] = frozenset({"security", "architecture", "concurrency", "contract"})`.
  - `validate_review_tier(raw: str | None) -> str`: strict design-time validator called only by `check_task_contract.py`. When `raw is None`, returns `"standard"`. Strips whitespace; if `raw` was explicitly provided as empty `""` or empty quotes `""` / `''`, raises `ValueError("review_tier '' must be one of: full, standard, skip")`; unquotes matching outer `"`/`'`, lowercases, and raises `ValueError(f"review_tier {val!r} must be one of: full, standard, skip")` if not in `ALLOWED_REVIEW_TIERS`.
  - `coerce_review_tier(raw: str | None) -> str`: lenient runtime normalizer called by `needs_task_review` and `lifecycle_runner.py`. Returns `"standard"` when `raw is None`; strips whitespace and matching outer quotes, lowercases, and returns the tier if in `ALLOWED_REVIEW_TIERS`, else `"standard"` (never raising `ValueError`, preserving compatibility with `lifecycle_runner._parse_task_frontmatter` returning `""` on omitted tiers and legacy values like `"#not-comment"` in `tests/test_fpg_runner_personas.py:2013-2016`).
  - Default `_default_is_test(path: str) -> bool`: uses `TriageSurfaceRegistry.is_test_file` from `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py` (with lightweight filename/directory fallback `test_*` / `*_test.*` / `tests/` if registry import is unavailable).
  - `count_non_test_production_modules(changed_paths: Iterable[str], *, charter: Charter | None = None, is_test: Callable[[str], bool] | None = None) -> list[str]`: normalizes leading `./`, deduplicates while preserving order, and retains paths where `project_charter.is_production_path(p, charter, is_test or _default_is_test)` is `True`.
  - `needs_task_review(*, review_tier: str | None, labels: Iterable[str], changed_paths: Iterable[str], deviations_from_task: Iterable[str] = (), charter: Charter | None = None, is_test: Callable[[str], bool] | None = None) -> bool`: coerces `tier = coerce_review_tier(review_tier)`; returns `True` if `tier == "full"` or `any(str(d).strip() for d in deviations_from_task)`; returns `False` if `tier == "skip"`; otherwise returns `bool({str(x).strip().lower() for x in labels if str(x).strip()} & HIGH_RISK_LABELS) or len(count_non_test_production_modules(changed_paths, charter=charter, is_test=is_test)) > 2`.
- **New contract — `check_task_contract.py` frontmatter validation**:
  - Import `_task_review_policy` by adding `KIT_ROOT / "scripts"` to `sys.path`.
  - In `check_task`, when `text.startswith("---\n")` and `"\n---"` is in `text`, scan frontmatter lines for `^review_tier:\s*(.*)$`. If matched: extract raw value (stripping inline `#` comments outside quotes); if empty or `validate_review_tier` raises `ValueError`, call `check.problem(f"{stem}:frontmatter", f"review_tier {raw_val!r} must be one of: full, standard, skip")`. If `validate_review_tier` returns `"skip"`, also parse frontmatter `labels:` and if any label intersects `HIGH_RISK_LABELS`, append a non-blocking warning to `check.warnings` (`f"{stem}:frontmatter: review_tier 'skip' suppresses routine label review on high-risk labels {sorted(matched)}"`). Omitted `review_tier:` remains valid (`"standard"`).

## Definition of Done

- [x] `scripts/_task_review_policy.py` defines `ALLOWED_REVIEW_TIERS`, `HIGH_RISK_LABELS`, `validate_review_tier`, `coerce_review_tier`, `count_non_test_production_modules`, and `needs_task_review` using `project_charter.is_production_path` (V2) — 5 passed
- [x] `check_task_contract.py` rejects invalid or empty explicit `review_tier` frontmatter values, warns when `"skip"` pairs with `HIGH_RISK_LABELS`, and accepts omitted, `"full"`, `"standard"`, and `"skip"` tiers (V2) — 5 passed
- [x] Live-store `tmp_path` isolation sentinel verifies all paths stay inside `tmp_path` and `*.vi.md` / `.devtool/**` are never counted (V2) — 5 passed
- [x] Existing `check_task_contract`, `R10`, and production-classifier regression suites pass cleanly (V3) — 84 passed
- [x] Lint, format, and type checks pass across all Allowed files (V4) — ruff check, ruff format --check, and mypy passed (0 issues)
- [x] Assigned BDD scenarios pass with a fresh JUnit XML report at `build/test-results/lfwh-task-01.xml` (V5) — 5 passed, fresh XML verified

## Dependencies & Blockers

- None.

## References & Rollback

- Reference HLD: [lean_factory_workflow_hardening.md](../../epic/lean_factory_workflow_hardening/lean_factory_workflow_hardening.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/check_task_contract.py` and delete `scripts/_task_review_policy.py` and `tests/test_lfwh_task_review_policy_integration.py`.
