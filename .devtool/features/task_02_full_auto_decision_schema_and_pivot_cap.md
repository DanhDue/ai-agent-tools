---
id: "task_02_full_auto_decision_schema_and_pivot_cap"
status: "todo"
priority: "high"
assignee: null
epic: "dispatch_supervision_pool_and_full_auto_safety"
dueDate: null
created: "2026-12-18T10:30:00+07:00"
modified: "2026-12-18T10:30:00+07:00"
completedAt: null
labels: ["security", "concurrency", "contract", "feature"]
order: "a02"
review_tier: "full"
---

# Task 02: Enforce Canonical Full Auto Decision Stages, Anti-Bypass pivot_key Normalization, and Atomic FIX_LOOP Pivot Cap

Epic: [dispatch_supervision_pool_and_full_auto_safety](../epic/dispatch_supervision_pool_and_full_auto_safety/dispatch_supervision_pool_and_full_auto_safety.md)

## Requirement Analysis

Harden interactive and CLI Full Auto `log-decision` safety and ergonomics (`Obs 2360, 2361`):

1. **Explicit canonical `stage`, schema error hints, `post-Round-2` wording & protocol example (`Obs 2360`)**: Remove the silent `stage="cross_model_review"` default in `scripts/full_auto_mode.py:_validate_and_normalize_decision_payload()`, add `--stage <stage>` to `d3nexus full-auto log-decision`, validate `stage` against canonical `ALLOWED_DECISION_STAGES = ("stage_1", "design_critic", "gate_1", "stage_2", "principal_review", "gate_2", "gate_3", "implementation", "task_review", "cross_model_review", "gate4")` (normalizing `"gate_4" -> "gate4"`), append a required/optional key + `ALLOWED_DECISION_STAGES` schema hint to every `ValueError`/`TypeError`, update `consume_arbiter_extra_round()` `post-Round-3` -> `post-Round-2`, document a complete worked `log-decision` JSON example and schema table in `skills/full-auto-on/arbiter-and-queue-protocol.md` (cross-linked from `skills/full-auto-on/SKILL.md`), and add the 1-line `"stage": "stage_1"` `(amend)` in `tests/test_dtrp_full_auto_design_pass_integration.py:304`.
2. **Anti-bypass `pivot_key` canonicalization & atomic `FIX_LOOP` `pivot_counts` cap (`Obs 2361`)**: Prevent interactive callers from minting per-round keys in `full_auto_mode.json` `pivot_counts` while preserving real code identifiers ending in `_pass1`/`_pass2`/`_r1` (such as `run_fix_pass1` or `scripts/triage_pass2.py:18`): reject synthetic round suffixes on caller-supplied `payload["pivot_key"]` overrides and colon/slash-delimited synthetic `:round2`/`:r2`/`:attempt2`/`:pass2` suffixes on `FIX_LOOP` fields, enforce deterministic `compute_pivot_key()` (or `<stage>:<epic_slug>` / `<stage>:<task_id>` when stage-scoped), and atomically check-and-increment `pivot_counts` under `_full_auto_lock(primary_root)` inside `log_decision(..., enforce_pivot_cap: bool = True)` — raising `PivotExhaustedError` (`PIVOT_EXHAUSTED_FIX_LOOP`, CLI exit `2`) on repeat `FIX_LOOP` without appending a second JSONL decision record.

## Files

Allowed files:
- `scripts/full_auto_mode.py`
- `skills/full-auto-on/arbiter-and-queue-protocol.md`
- `skills/full-auto-on/SKILL.md`
- `tests/test_dtrp_full_auto_design_pass_integration.py` (amend) — Obs 2360 adds explicit stage='stage_1' to log_decision test fixture at L304 after removing silent cross_model_review default
- `tests/test_dspf_full_auto_safety_integration.py` (new)

Read-only context:
- `.devtool/epic/dispatch_supervision_pool_and_full_auto_safety/dispatch_supervision_pool_and_full_auto_safety.md`
- `.devtool/epic/dispatch_supervision_pool_and_full_auto_safety/bdd_scenarios.md`
- `tests/test_fam_state_and_ledger.py`
- `tests/test_fam_runner_arbiter.py`
- `tests/test_fam_lifecycle_hooks.py`
- `tests/test_fam_end_to_end_acceptance.py`
- `tests/test_fam_skill_contracts.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`, `d3nexus:python-quality-check`, and `d3nexus:doc_quality_check`.
- Holding `_full_auto_lock(primary_root)` across reading `full_auto_mode.json`, checking `pivot_counts.get(pkey, 0) >= 1`, writing `full_auto_mode.json`, and appending `full_auto_decisions.<safe_slug>.jsonl` eliminates any check-then-act window across linked worktrees while `enforce_pivot_cap: bool = True` lets `lifecycle_runner.py` pass `enforce_pivot_cap=False` after its batch `record_pivot_attempt` pre-check in Wave 3 (`task_05`).
- Scoping underscore/hyphen round-suffix rejection strictly to caller-supplied `pivot_key` overrides while checking only colon/slash-delimited synthetic suffixes (`:round2`, `:r2`, `:pass2`, `/round2`) on `reported_location`/`symbol` avoids false-positive rejections on authentic Python functions like `run_fix_pass1` (`SE-01`).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/full_auto_mode.py` (`1943` lines): `compute_pivot_key` (`L723-L748`), `record_pivot_attempt` (`L875-L899`), `consume_arbiter_extra_round` (`L901-L922`), `_validate_and_normalize_decision_payload` (`L924-L1060`), `log_decision` (`L1063-L1091`), and CLI `log-decision` parser/handler (`L1740-L1925`).
  - `skills/full-auto-on/arbiter-and-queue-protocol.md` (`157` lines): §2 Decision Ledger & Arbiter Protocol (`L20-L75`).
  - `skills/full-auto-on/SKILL.md` (`45` lines): `log-decision` reference (`L1-L45`).
- **Downstream Callers**: `tests/test_fam_state_and_ledger.py`, `tests/test_fam_runner_arbiter.py`, `tests/test_fam_lifecycle_hooks.py`, `tests/test_fam_end_to_end_acceptance.py`, `tests/test_fam_skill_contracts.py`, `tests/test_dtrp_full_auto_design_pass_integration.py`, `tests/test_mrtr_prompts_and_symmetry_integration.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 95% line and branch coverage on `_validate_and_normalize_decision_payload`, `log_decision`, and `cmd_log_decision`.

### BDD SCENARIOS

Covers: DSPF-HP-02, DSPF-EC-02, DSPF-ST-02, DSPF-AR-02, DSPF-FR-02

```gherkin
Scenario: [DSPF-HP-02] [Tier C - Integration] d3nexus full-auto log-decision validates canonical ALLOWED_DECISION_STAGES, supports --stage, logs the documented JSON example, and uses post-Round-2 wording
Given a temporary git repository armed via "d3nexus full-auto on --epics demo-epic --base main --for 12"
When "d3nexus full-auto log-decision --epic demo-epic --stage principal_review" executes with the documented JSON example from "skills/full-auto-on/arbiter-and-queue-protocol.md" (and a second call passes "\"stage\": \"gate_4\"" in JSON)
Then both commands exit with code 0, assign monotonic IDs "FAD-01" ("stage == 'principal_review'") and "FAD-02" ("stage == 'gate4'"), and "consume_arbiter_extra_round" docstrings and protocol docs reference "post-Round-2" with zero "post-Round-3" occurrences

Scenario: [DSPF-EC-02] [Tier C - Integration] Anti-bypass pivot_key normalization blocks round-suffixed overrides while accepting real Python symbols and paths ending in _pass1 or _pass2
Given an armed Full Auto temporary repository for epic "demo-epic"
When (a) "log_decision" is called for "trigger='FIX_LOOP'" with authentic Python symbol "run_fix_pass1" at "scripts/manage_worker_pool.py:2243" (and "triage_pass2" at "scripts/triage_pass2.py:18"), and (b) a caller attempts to bypass "MAX_PIVOTS_PER_KEY = 1" by passing "pivot_key='cross_model_review:demo-epic:round2'", "pivot_key='scripts/manage_worker_pool.py::run_fix_pass1:r2'", or "symbol='run_fix_pass1:round2'"
Then calls in (a) succeed and record canonical structural keys "scripts/manage_worker_pool.py::run_fix_pass1" and "scripts/triage_pass2.py::triage_pass2"
And every synthetic round-suffixed call in (b) raises "ValueError" (CLI exit non-zero) without writing to the decision ledger

Scenario: [DSPF-ST-02] [Tier C - Integration] Interactive log-decision increments pivot_counts to 1 on first FIX_LOOP and fails closed exit 2 with PIVOT_EXHAUSTED_FIX_LOOP on repeat without appending FAD-02
Given an armed Full Auto temporary repository for epic "demo-epic"
When "d3nexus full-auto log-decision --epic demo-epic" runs once with "stage='cross_model_review'", "trigger='FIX_LOOP'", "reported_location='scripts/foo.py:40'", and "symbol='run_sync'", and then runs a second time for the same function at line-shifted "reported_location='scripts/foo.py:78'"
Then the first call exits 0, records "FAD-01", and sets "pivot_counts['scripts/foo.py::run_sync'] == 1" in "full_auto_mode.json"
And the second call exits with code 2 printing "PIVOT_EXHAUSTED_FIX_LOOP", leaves "pivot_counts['scripts/foo.py::run_sync'] == 1", and leaves "full_auto_decisions.demo-epic.jsonl" with exactly 1 line ("FAD-01")

Scenario: [DSPF-AR-02] [Tier C - Integration] log_decision(..., enforce_pivot_cap=False) preserves exact single-increment idempotence with record_pivot_attempt under _full_auto_lock
Given an armed Full Auto temporary repository where "record_pivot_attempt(repo, 'scripts/bar.py::parse')" has just returned "(True, 1)"
When "full_auto_mode.log_decision(repo, 'demo-epic', payload, enforce_pivot_cap=False)" runs for that same "FIX_LOOP" payload, followed by a second round calling "record_pivot_attempt(repo, 'scripts/bar.py::parse')"
Then the Round 1 "log_decision" appends "FAD-01" while keeping "pivot_counts['scripts/bar.py::parse'] == 1"
And Round 2 "record_pivot_attempt" immediately returns "(False, 1)" triggering "PIVOT_EXHAUSTED_FIX_LOOP"

Scenario: [DSPF-FR-02] [Tier C - Integration] full_auto_mode.log_decision fails closed with schema hints and ALLOWED_DECISION_STAGES when stage or decided_by_persona is missing or misspelled
Given an armed Full Auto temporary repository for epic "demo-epic"
When "d3nexus full-auto log-decision --epic demo-epic" runs with (a) omitted "stage" and no "--stage", (b) misspelled "stage='principal-review'", and (c) omitted "decided_by_persona"
Then all three invocations exit non-zero, leave the decision ledger empty, and print error messages containing "Required keys:" and the canonical "ALLOWED_DECISION_STAGES" list
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_full_auto_safety_integration.py::test_dspf_hp_02_canonical_stages_cli_flag_and_protocol_example` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_full_auto_safety_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_state_and_ledger.py tests/test_fam_runner_arbiter.py tests/test_fam_lifecycle_hooks.py tests/test_fam_end_to_end_acceptance.py tests/test_fam_skill_contracts.py tests/test_dtrp_full_auto_design_pass_integration.py tests/test_mrtr_prompts_and_symmetry_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/full_auto_mode.py tests/test_dtrp_full_auto_design_pass_integration.py tests/test_dspf_full_auto_safety_integration.py && ruff format --check tests/test_dtrp_full_auto_design_pass_integration.py tests/test_dspf_full_auto_safety_integration.py && mypy scripts/full_auto_mode.py tests/test_dtrp_full_auto_design_pass_integration.py tests/test_dspf_full_auto_safety_integration.py --ignore-missing-imports --follow-imports=silent && python3 skills/doc_quality_check/resources/scripts/check_document.py skills/full-auto-on/arbiter-and-queue-protocol.md skills/full-auto-on/SKILL.md` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dspf-task-02.xml tests/test_dspf_full_auto_safety_integration.py` | exit 0; results build/test-results/dspf-task-02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/full_auto_mode.py`, `L901-L1091`)**:
  - Define `ALLOWED_DECISION_STAGES: tuple[str, ...] = ("stage_1", "design_critic", "gate_1", "stage_2", "principal_review", "gate_2", "gate_3", "implementation", "task_review", "cross_model_review", "gate4")`, `TASK_SCOPED_DECISION_STAGES: frozenset[str] = frozenset({"implementation", "task_review"})`, and `MAX_PIVOTS_PER_KEY = 1`.
  - Define `DECISION_SCHEMA_HINT = "Required keys: stage (one of: " + ", ".join(ALLOWED_DECISION_STAGES) + "), trigger, decided_by_persona ('ai_architect_reviewer'), options (2-3 [{id, summary, tradeoffs}]), selected_option, rationale. Optional: round, reported_location, symbol, category, pivot_key, decided_by_model, contract_gap_note, applied_commit_sha."` and append `f" ({DECISION_SCHEMA_HINT})"` to every `ValueError` and `TypeError` raised inside `_validate_and_normalize_decision_payload()`.
  - Normalize `raw_stage = str(payload.get("stage") or "").strip().lower()`; map `"gate_4" -> "gate4"`; if `raw_stage not in ALLOWED_DECISION_STAGES`, raise `ValueError(f"stage must be one of {list(ALLOWED_DECISION_STAGES)}, got {payload.get('stage')!r} ({DECISION_SCHEMA_HINT})")`. Add `--stage` to `log-decision` CLI parser populating `payload["stage"]` when not already set in JSON.
  - **Anti-bypass `pivot_key` normalization (Guardrail #3)**:
    - Define `_EXPLICIT_PIVOT_ROUND_SUFFIX_RE = re.compile(r"(?:[:/_-](?:round|r|attempt|pass)[-_]?\d+)$", re.IGNORECASE)`, `_SYNTHETIC_COLON_ROUND_SUFFIX_RE = re.compile(r"(?:[:/](?:round|r|attempt|pass)[-_]?\d+)$", re.IGNORECASE)`, and `_VALID_TASK_ID_RE = re.compile(r"^task_[a-z0-9_]+$")`.
    - If `explicit_pivot` (`payload.get("pivot_key")`) is a non-empty string and `_EXPLICIT_PIVOT_ROUND_SUFFIX_RE.search(explicit_pivot.strip())`: raise `ValueError`.
    - When `trigger.upper() == "FIX_LOOP"`, reject `_SYNTHETIC_COLON_ROUND_SUFFIX_RE` on `reported_location` (after stripping valid numeric line spans `:142`), `symbol_val`, `embedded_symbol`, and `category_val` — **never** applying underscore `_r1`/`_pass1`/`_pass2` rejection to `reported_location` or `symbol_val` so real Python identifiers like `run_fix_pass1` and file paths like `scripts/triage_pass2.py:18` succeed!
    - When `reported_location` names a concrete path (or `symbol_val or embedded_symbol or category_val` with non-empty `reported_location`), compute `canonical_pkey = compute_pivot_key(reported_location, symbol=symbol_val, category=category_val)`. If `explicit_pivot` was also supplied and `explicit_pivot.strip() != canonical_pkey`:
      - On epic-scoped stages (`raw_stage not in TASK_SCOPED_DECISION_STAGES`), allow `explicit_pivot.strip() == f"{raw_stage}:{epic_slug}"` only when `not reported_location`, otherwise raise `ValueError` so callers cannot override `canonical_pkey`!
      - On task-scoped stages (`raw_stage in TASK_SCOPED_DECISION_STAGES`), allow `f"{raw_stage}:{target_id}"` only when `_VALID_TASK_ID_RE.fullmatch(target_id)` and not `_EXPLICIT_PIVOT_ROUND_SUFFIX_RE.search(target_id)`, otherwise raise `ValueError`.
    - When `not reported_location` and `not explicit_pivot`: set `pivot_key = f"{raw_stage}:{epic_slug}::{discriminator}"` when `symbol_val or category_val` is present on epic-scoped stages (or `f"{raw_stage}:{epic_slug}"` on non-`FIX_LOOP` entries).
  - Define `class PivotExhaustedError(ValueError): pass`. In `log_decision(root, epic_slug, payload, *, commit_sha=None, now_utc=None, enforce_pivot_cap: bool = True)`: inside `with _full_auto_lock(primary_root):`, when `enforce_pivot_cap and record["trigger"].upper() == "FIX_LOOP"`, read `raw = _read_raw_state(primary_root)`, check `current = int((raw.get("pivot_counts") or {}).get(record["pivot_key"], 0))`; if `current >= MAX_PIVOTS_PER_KEY`, raise `PivotExhaustedError(f"PIVOT_EXHAUSTED_FIX_LOOP: structural pivot_key '{record['pivot_key']}' already exhausted its +1 Root-Cause Pivot cap (count={current}); disarm or escalate to Role 1.0")` (catching `PivotExhaustedError` in CLI `main`/`cmd_log_decision` to exit `2`!). Otherwise update `state["pivot_counts"][record["pivot_key"]] = current + 1` via `_write_json_atomic(_state_path(primary_root), state)` before `_append_jsonl_synced(ledger_path, record)`.

## Definition of Done

- [ ] `full_auto_mode.py` requires explicit canonical `stage` (`ALLOWED_DECISION_STAGES` + `--stage`), emits schema hints on invalid payloads, updates `post-Round-3` to `post-Round-2`, and `arbiter-and-queue-protocol.md` documents a complete working `log-decision` JSON example (V2, V3, V4)
- [ ] Anti-bypass `pivot_key` normalization blocks round-suffixed overrides while accepting authentic `_pass1`/`_pass2` Python symbols and file paths, and interactive `FIX_LOOP` calls atomically increment `pivot_counts` once and exit `2` with `PIVOT_EXHAUSTED_FIX_LOOP` on repeat (V2, V3)
- [ ] Existing `test_fam_*` and amended `test_dtrp_full_auto_design_pass_integration.py` regression suites pass without regressions (V3)
- [ ] `ruff check`, `ruff format --check`, `mypy`, and `check_document.py` pass across all Allowed files (V4)
- [ ] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/dspf-task-02.xml` (V5)

## Dependencies & Blockers

- Blocked by: None (Wave 1).

## References & Rollback

- Reference HLD: [dispatch_supervision_pool_and_full_auto_safety.md](../epic/dispatch_supervision_pool_and_full_auto_safety/dispatch_supervision_pool_and_full_auto_safety.md)
- Rollback: Revert `scripts/full_auto_mode.py`, `skills/full-auto-on/arbiter-and-queue-protocol.md`, `skills/full-auto-on/SKILL.md`, and `tests/test_dtrp_full_auto_design_pass_integration.py`; delete `tests/test_dspf_full_auto_safety_integration.py`.
