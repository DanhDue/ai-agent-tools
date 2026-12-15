---
id: "task_01_charter_module"
status: "done"
priority: "high"
assignee: null
epic: "project_charter_backpressure"
dueDate: null
created: "2026-12-14T16:30:00+07:00"
modified: "2026-12-15T09:10:43Z"
completedAt: "2026-12-15T09:10:43Z"
labels: ["architecture", "charter"]
order: "a01"
review_tier: "full"
---

# Task 01: The Charter Module: Load, Validate, Load-Bearing Test and Production Classifier

Epic: [project_charter_backpressure](../../epic/project_charter_backpressure/project_charter_backpressure.md)

## Requirement Analysis

Every later task reads the repository charter. This task creates the one module that loads and validates `.agents/config/charter.json`, answers whether a path is load-bearing, classifies a path as production or documentation, and applies the "may edit" rule to a task's `Allowed files`. It also adds the loader skill scripts use to reach the module, and the shared test support of the epic.

## Files

Allowed files:
- `scripts/project_charter.py` (new)
- `skills/dev-implementation/resources/scripts/design_risks.py`
- `tests/pcb_support.py` (new)
- `tests/test_pcb_charter_unit.py` (new)
- `tests/test_pcb_charter_git_integration.py` (new)

Read-only context:
- `.devtool/epic/project_charter_backpressure/project_charter_backpressure.md`
- `.devtool/epic/project_charter_backpressure/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `scripts/persona_config.py`
- `scripts/full_auto_mode.py`
- `tests/dtrp_support.py`
- `tests/vint_support.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- One module owns the charter so that no consumer parses the file itself; a second parser would drift on the first new key.
- The module lives in `scripts/` because `resume_context.py` and the queue check live there and must not import from a skill directory. It uses the standard library only.
- The glob matcher is a copy of `task_contract.path_matches` held equal by a test, not an import, for the same reason.
- The test support carries every fixture builder of the epic, so that later tasks, which run in parallel, never edit a shared test file.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/project_charter.py` (new): `CHARTER_PATH`, `TIERS`, `STRICT_TIER`, `DEFAULT_MAX_AWAITING`, `DOC_SUFFIXES`, `CharterError`, `Charter`, `path_matches`, `parse_charter`, `load_charter`, `is_load_bearing`, `is_production_path`, `first_load_bearing`, `summary`.
  - `skills/dev-implementation/resources/scripts/design_risks.py` (591 lines): `PERSONA_CONFIG_PATH` and `persona_config_module` (L517-L519), `_load_module` (ends L514); new `PROJECT_CHARTER_PATH` and `project_charter_module`. No other line of the file changes in this task.
  - `tests/pcb_support.py` (new): the helpers listed under Decisions Already Made.
- **Downstream Callers**: none yet; Tasks 03 to 08 are the first callers.
- **Cross-Platform Bridges**: the charter file `.agents/config/charter.json`, read from the working tree and through `git show`.
- **Target Coverage Threshold**: every validation message, every branch of the three predicates and both forms of `load_charter` have a test.

### BDD SCENARIOS

Covers: PCB-HP-01, PCB-EC-01, PCB-EC-02, PCB-EC-03, PCB-EC-11, PCB-AR-08, PCB-FR-09

```gherkin
Scenario: [PCB-HP-01] [Tier A - Unit] A charter with only the required keys takes the defaults
Given the charter text '{"schema_version": 1, "tier": "greenfield"}'
When "project_charter.parse_charter" reads it
Then the result has tier "greenfield", empty "load_bearing_paths", empty "behaviour_doc_paths" and "max_epics_awaiting_finish" equal to 3
And "project_charter.summary" of the result is "charter: tier=greenfield load_bearing_paths=0 behaviour_doc_paths=0 max_epics_awaiting_finish=3"
And "project_charter.summary(None)" is "charter: absent"

Scenario: [PCB-EC-01] [Tier A - Unit] Each invalid charter is rejected with one message
Given each charter text of this table
  | text | message |
  | not json | charter is not valid JSON |
  | [] | charter is not an object |
  | {"schema_version": 1} | missing key 'tier' |
  | {"schema_version": 1, "tier": "oss", "load_bearing_path": []} | unknown key 'load_bearing_path' |
  | {"schema_version": 1, "tier": "oss", "load_bearing_paths": "src/**"} | key 'load_bearing_paths' has the wrong type |
  | {"schema_version": 1, "tier": "oss", "max_epics_awaiting_finish": true} | key 'max_epics_awaiting_finish' has the wrong type |
  | {"schema_version": 2, "tier": "oss"} | schema_version must be 1 |
  | {"schema_version": 1, "tier": "prod"} | tier 'prod' is not one of revival, greenfield, oss, client-production |
  | {"schema_version": 1, "tier": "oss", "max_epics_awaiting_finish": 0} | max_epics_awaiting_finish must be at least 1 |
  | {"schema_version": 1, "tier": "oss", "load_bearing_paths": [""]} | 'load_bearing_paths' holds an empty glob |
  | {"schema_version": 1, "tier": "oss", "behaviour_doc_paths": ["/etc/**"]} | 'behaviour_doc_paths' holds an absolute glob: /etc/** |
When "project_charter.parse_charter" reads the text
Then it raises "CharterError" whose message equals the message of the row

Scenario: [PCB-EC-02] [Tier A - Unit] Load-bearing matching follows the glob dialect and always includes the charter file
Given the oss charter with the extra load-bearing glob "**/*.sql"
When "project_charter.is_load_bearing" is asked about each path
Then it is true for "src/pay/ledger.py", "src/pay/a/b.py", "scripts/verify.sh", "db/x.sql", "x.sql" and ".agents/config/charter.json"
And it is false for "src/payments.py", "scripts/verify.sh.bak" and "docs/guide.md"
And with the charter None it is false for every one of those paths, ".agents/config/charter.json" included

Scenario: [PCB-EC-03] [Tier A - Unit] The production classifier separates code, declared documents and plain documents
Given the oss charter with the extra behaviour glob "requirements.txt" and a test predicate that is true only for "tests/test_a.py"
When "project_charter.is_production_path" is asked about each path
Then it is true for "src/a.py", "skills/x/SKILL.md", "skills/x/references/y.md" and "requirements.txt"
And it is false for "docs/guide.md", "CHANGELOG.md", "skills/x/SKILL.vi.md", ".devtool/epic/x/a.py", "tests/test_a.py" and "notes.txt"
And with the charter None it is true for "src/a.py" and false for "skills/x/SKILL.md" and "requirements.txt"

Scenario: [PCB-EC-11] [Tier A - Unit] An Allowed files glob is resolved with the matcher that enforces it
Given the tracked files "hooks.json" and "src/pay/ledger.py" and a charter whose "load_bearing_paths" is ["hooks.json", "src/pay/**"]
When "first_load_bearing" runs for the single entry "**/*.json" that is not marked new
Then it returns "hooks.json"
When it runs for the single entry "src/*" that is not marked new
Then it returns None

Scenario: [PCB-AR-08] [Tier A - Unit] The charter module's glob matcher equals the task-contract matcher
Given a table of at least twelve pattern and path pairs that covers "**/", "**", "*", "?" and literal text
When each pair is given to the charter module's matcher and to "task_contract.path_matches"
Then the two answers are equal for every pair

Scenario: [PCB-FR-09] [Tier C - Integration] Reading the charter at a git ref distinguishes absent from unreadable
Given a git repository whose commit "A" has no charter and whose commit "B" adds the oss charter
When "project_charter.load_charter" reads the ref of "A", the ref of "B" and the ref "no-such-ref"
Then it returns None for "A", a charter with tier "oss" for "B" and raises "CharterError" for "no-such-ref"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_charter_unit.py::test_pcb_hp_01_a_charter_with_only_the_required_keys_takes_the_defaults` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_charter_unit.py tests/test_pcb_charter_git_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_design_risks_unit.py tests/test_dtrp_readiness_r9_integration.py skills/dev-implementation/resources/scripts/test_run_task_checks.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/project_charter.py skills/dev-implementation/resources/scripts/design_risks.py tests/pcb_support.py tests/test_pcb_charter_unit.py tests/test_pcb_charter_git_integration.py && ruff format --check scripts/project_charter.py skills/dev-implementation/resources/scripts/design_risks.py tests/pcb_support.py tests/test_pcb_charter_unit.py tests/test_pcb_charter_git_integration.py && mypy scripts/project_charter.py skills/dev-implementation/resources/scripts/design_risks.py tests/pcb_support.py tests/test_pcb_charter_unit.py tests/test_pcb_charter_git_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/pcb-task-01.xml tests/test_pcb_charter_unit.py tests/test_pcb_charter_git_integration.py` | exit 0; results build/test-results/pcb-task-01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`task_contract.py`, `path_matches`, L1027-L1040)**: the glob dialect is `**/` (zero or more directories), `**` (any text), `*` (any text without `/`), `?` (one character other than `/`), everything else literal, matched with `re.fullmatch`. `tests/test_pcb_charter_unit.py` loads `task_contract` with `vint_support.load_script_module("task_contract")` and compares the two matchers on a table of at least twelve pairs.
- **Source (`design_risks.py`)**: `persona_config_module()` returns `_load_module(PERSONA_CONFIG_PATH, "_dtrp_persona_config")`. Add `PROJECT_CHARTER_PATH` beside `PERSONA_CONFIG_PATH`, pointing at `scripts/project_charter.py` of the kit, and `project_charter_module() -> ModuleType` returning `_load_module(PROJECT_CHARTER_PATH, "_pcb_project_charter")`.
- **New contract — constants**: `CHARTER_PATH = ".agents/config/charter.json"`, `TIERS = ("revival", "greenfield", "oss", "client-production")`, `STRICT_TIER = "client-production"`, `DEFAULT_MAX_AWAITING = 3`, `DOC_SUFFIXES = (".md", ".mdx", ".rst", ".txt", ".adoc")`. `CharterError(Exception)`. `Charter` is a frozen dataclass with `tier: str`, `load_bearing_paths: tuple[str, ...]`, `behaviour_doc_paths: tuple[str, ...]`, `max_epics_awaiting_finish: int`.
- **New contract — `parse_charter(text: str) -> Charter`**: keys are `schema_version` (required, the integer 1), `tier` (required), `load_bearing_paths` and `behaviour_doc_paths` (optional lists of strings, default empty), `max_epics_awaiting_finish` (optional integer, default 3). It raises `CharterError` with exactly one of these messages, checked in this order: `charter is not valid JSON`; `charter is not an object`; `missing key '<key>'` (`schema_version` before `tier`); `unknown key '<key>'` (the first in sorted order); `key '<key>' has the wrong type` (a boolean is not an integer; a list element that is not a string is a wrong type); `schema_version must be 1`; `tier '<value>' is not one of revival, greenfield, oss, client-production`; `max_epics_awaiting_finish must be at least 1`; `'<key>' holds an empty glob`; `'<key>' holds an absolute glob: <glob>` (a glob that starts with `/`).
- **New contract — `load_charter(root: Path, ref: str | None = None) -> Charter | None`**: with `ref` None it reads `root / CHARTER_PATH` and returns None when the file does not exist. With a ref it first runs `git -C <root> rev-parse --verify --quiet <ref>^{commit}` and raises `CharterError(f"cannot read the charter at {ref}")` when that fails; then `git -C <root> cat-file -e <ref>:.agents/config/charter.json` decides absent (return None) and `git show` reads the text. An existing but invalid charter raises the `CharterError` of `parse_charter`.
- **New contract — `path_matches(pattern: str, path: str) -> bool`**: the module's matcher in the dialect above; public, because `design_risks._resolve` (Task 04) and the tests call it.
- **New contract — `is_load_bearing(path, charter)`**: False when `charter` is None. True when `path == CHARTER_PATH` or the path matches any glob of `load_bearing_paths`.
- **New contract — `is_production_path(path, charter, is_test)`**: False when the path starts with `.devtool/`, ends with `.vi.md`, or `is_test(path)` is true. Otherwise True when `path.lower()` does not end with one of `DOC_SUFFIXES`, or when `charter` is not None and the path matches a glob of `behaviour_doc_paths`.
- **New contract — `first_load_bearing(entries, tracked, charter) -> str | None`**: `entries` is an iterable of `(pattern, is_new)`. Strip a leading `./` from each pattern. An entry with `is_new` true contributes the pattern itself. Any other entry contributes the tracked names that the module's own matcher matches against the pattern, and the names that start with the pattern, stripped of a trailing `/`, plus `/`; an entry that resolves to nothing contributes the pattern itself. Do not use `fnmatch`: it disagrees with the dialect that enforces `Allowed files` (`**/*.json` must reach the root file `hooks.json`, and `src/*` must not reach `src/pay/ledger.py`). Return the smallest load-bearing candidate in sorted order, or None.
- **New contract — `summary(charter)`**: `charter: absent` for None, else `charter: tier=<tier> load_bearing_paths=<n> behaviour_doc_paths=<n> max_epics_awaiting_finish=<m>`.
- **New contract — `tests/pcb_support.py`**: `KIT_ROOT`; `charter_module() -> ModuleType` (loads `scripts/project_charter.py` by path, cached, the way `dtrp_support.full_auto_module` loads `full_auto_mode`); `OSS_CHARTER`, the oss charter of the BDD suite as a dict; `charter_text(**overrides: object) -> str`, the JSON text of `OSS_CHARTER` updated by `overrides`, where a value of None removes the key; `BASE_FILES`, a mapping that tracks `src/pay/ledger.py`, `scripts/verify.sh`, `skills/demo/SKILL.md`, `docs/guide.md` and `src/calc.py`; `design_repo(tmp_path, *, charter: str | None = <oss text>, tasks=None, hld=None) -> Path`, which calls `dtrp_support.make_design_repo` with `BASE_FILES` and the charter in `base_files`; `audit_epic(tmp_path, *, main_charter: str | None, files: Mapping[str, str | None], registry=None) -> vint_support.FixtureEpic`, built like `dtrp_support.audit_fixture_epic` (same `AUDIT_GREEN_ROW`, same Design model line through the `hld_text` patch) with `BASE_FILES` and the charter in the base commit and one done task `task_01_demo` whose `allowed` and `files` are `files`; `run_audit(epic, *args) -> subprocess.CompletedProcess[str]`; `ledger_entry(epic: str, *, gate: int = 4, revoked: bool = False) -> dict[str, object]` with the keys `timestamp`, `epic`, `gate`, `commit`, `approved`, `deviations`, `by`, plus `"status": "REVOKED"` and an `approved` text beginning `REVOKED:` when `revoked`; `queue_repo(tmp_path, *, charter: str | None = <oss text>, statuses: Mapping[str, str] | None = None, ledger: Sequence[Mapping[str, object]] | None = None) -> Path`, a repository on `main` whose HLD `.devtool/epic/<slug>/<slug>.md` holds `- **Status**: <status>` for each slug (default `alpha`, `beta`, `gamma`, each `Packaged`), committed, and whose untracked `.devtool/state/gate_ledger.jsonl` holds `ledger` (default one Gate 4 entry per slug); `run_back_pressure(repo, *args) -> subprocess.CompletedProcess[str]`, which runs `scripts/back_pressure.py` of the kit with `cwd=repo` and the home directories inside `repo.parent`. Every subprocess helper sets `HOME`, `REAL_HOME` and `GIT_CONFIG_GLOBAL=/dev/null` as `dtrp_support.readiness` does.
- **Decision — live-store sentinel**: `tests/test_pcb_charter_unit.py` holds `test_pcb_fixtures_stay_inside_tmp_path`, which asserts that `queue_repo(tmp_path)` and its `.devtool/state` directory resolve inside `tmp_path` and that `full_auto_mode.resolve_primary_repo_root` of that repository is the repository itself.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_pcb_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[PCB-EC-04] [Tier C - Integration]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies and give read-only git fixtures module scope.

## Definition of Done

- [x] A charter with only the required keys takes the defaults, and `summary` prints both forms (V2) — exit 0, 68 passed
- [x] Each of the eleven invalid forms raises `CharterError` with its exact message (V2) — exit 0, 68 passed
- [x] `is_load_bearing`, `is_production_path` and `first_load_bearing` answer as the scenarios state, with and without a charter (V2) — exit 0, 68 passed
- [x] The module's matcher equals `task_contract.path_matches` on the shared table (V2) — exit 0, 68 passed
- [x] `load_charter` at a ref returns None for an absent file and raises for an unknown ref (V2) — exit 0, 68 passed
- [x] `design_risks.project_charter_module()` returns the module and the design-risk suites still pass (V3) — exit 0, 136 passed
- [x] The fixture builders stay inside `tmp_path` (V2) — exit 0, 68 passed
- [x] Lint, format and type checks pass on the five files (V4) — exit 0, ruff + mypy clean
- [x] The assigned scenarios pass with a fresh JUnit report (V5) — exit 0, 68 passed, build/test-results/pcb-task-01.xml

## Dependencies & Blockers

- None.

## References & Rollback

- Reference HLD: [project_charter_backpressure.md](../../epic/project_charter_backpressure/project_charter_backpressure.md)
- Rollback: Delete `scripts/project_charter.py`, `tests/pcb_support.py` and the two test files; revert `skills/dev-implementation/resources/scripts/design_risks.py`.
