---
id: "task_05_adhoc_artifacts_prompts_parser_needs_env_and_section53"
status: "done"
priority: "high"
assignee: null
epic: "external_review_isolation_and_failover"
dueDate: null
created: "2026-12-17T11:35:00+07:00"
modified: "2026-12-17T08:42:44Z"
completedAt: "2026-12-17T08:42:44Z"
labels: ["architecture", "contract", "feature"]
order: "a05"
review_tier: "full"
---

# Task 05: Persist Ad-Hoc Artifacts, Plumb --developer-note and Plan-Mode Prompts, Add FINDING_UNBRACKETED and effective_env Needs Preflight, and Register Section 53

Epic: [external_review_isolation_and_failover](../../epic/external_review_isolation_and_failover/external_review_isolation_and_failover.md)

## Requirement Analysis

Complete the final user-facing persistence, prompt hygiene, parser fallback, environment preflight, documentation, and Section `"53"` verification wiring for `external_review_isolation_and_failover` (`Obs 0050, 2167, 2259, 2264, 2273, 2342`; `LCD-3`):

1. **Ad-hoc & `--doc` artifact persistence (`Obs 2259`)**: Update `_finish_verdict()` and `_stream_adhoc_verdict()` in `run_external_review.py` to persist both `build/reviews/<safe_slug>_<kind>_adhoc_<sha[:7]>.raw.log` and `.md` (including Phase A Red-Team stance and Phase B findings table) without writing `principal_review.md` or `review_results.md` in the repository root or `.devtool/epic/`.
2. **`--developer-note` parity & `agy --sandbox --mode plan` prompt/`--effort` hygiene (`Obs 2273`)**: Thread `_append_developer_note()` across all 5 review entry points (`run_principal`, `run_principal_doc`, `run`, `run_adhoc_code`, `run_local`); qualify `## Mandatory Dynamic Probing Rule` (preserving the exact heading!) in both prompt templates and `_render_diff_payload()` for plan-only `agy --sandbox --mode plan`; and pass `--effort` to `agy` only when `effort != "none"` and `model_name` lacks an effort suffix.
3. **`FINDING_UNBRACKETED` parser fallback & `collect_facts()` `effective_env` `Needs:` check (`Obs 0050, 2167, 2264, 2342`; `LCD-3`)**: Add `FINDING_UNBRACKETED` (`<path>.<ext>:<locator>` + `—`/`–`) plus a 3-line format reminder at the end of `delta_round_context()`; build `effective_env` (`os.environ` + `kit_env`) in `collect_facts()`, print redacted `[Pre-check env] effective:` DB/port keys to `stderr`, and validate non-`C2`, non-`live` task `Verification` `Needs:` variables against `effective_env` before spawning HLD integration suites.
4. **Skill documentation sync & `scripts/verify.sh` Section `"53"`**: Concisely document `Needs:` preflight, quota `resets=` / `5H` wait guidance, detached `review_worktree`, and `--new-revision` in `skills/principal-review/SKILL.md`, `skills/cross-model-review/SKILL.md`, and `skills/dev-implementation/SKILL.md` (keeping `dev-implementation/SKILL.md` `<= 4500` words and zero unguarded `.vi.md` tokens), and register all five `tests/test_erif_*_integration.py` suites under Section `"53"` of `scripts/verify.sh`.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `skills/dev-implementation/references/external-review-prompt.md`
- `skills/principal-review/references/principal-review-prompt.md`
- `skills/principal-review/SKILL.md`
- `skills/cross-model-review/SKILL.md`
- `skills/dev-implementation/SKILL.md`
- `scripts/verify.sh`
- `tests/test_erif_e2e_acceptance_integration.py` (new)

Read-only context:
- `.devtool/epic/external_review_isolation_and_failover/external_review_isolation_and_failover.md`
- `.devtool/epic/external_review_isolation_and_failover/bdd_scenarios.md`
- `scripts/_worktree_storage.py`
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `tests/test_rpe_lifecycle_and_docs.py`
- `tests/test_gfhs_end_to_end_acceptance.py`
- `tests/test_fpg_english_only_text.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`, `d3nexus:python-quality-check`, and `d3nexus:doc_quality_check`.
- Requiring `<path>.<ext>:<locator>` (or repo-rooted `(?:bin|scripts|skills|tests|rules|hooks)/<path>:<locator>`) plus Unicode `—` or `–` in `FINDING_UNBRACKETED` (`LCD-3`) recovers unbracketed inline findings while keeping `test_run_external_review.py:695-703` (`- Important context: this is good documentation` -> `[]`) 100% immune to false positives.
- Building `effective_env` (`os.environ` + `_worktree_storage` / `kit_env`) *before* evaluating HLD `spec.needs` and task-table `Needs:` prevents false `PreconditionFailedError` aborts when `PYTHONPATH` or worktree tokens are injected by `kit_env` (`LCD-3`).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/run_external_review.py` (`7548` lines): `FINDING` (`L839-L848`), `_build_child_env` / `run_gate` (`L1085-L1106`, `L1493-L1511`), `collect_facts` (`L1671-L1859`), `_render_diff_payload` (`L1944-L1947`), `cli_command` (`L2077-L2151`), `parse_findings` (`L2380-L2394`), `via_ag_run` (`L3152-L3163`), `_stream_adhoc_verdict` (`L3651-L3698`), `_finish_verdict` (`L3852-L3890`), `run_principal_doc` (`L4509-L4550`), `delta_round_context` (`L4651-L4803`), `run_principal` (`L4861-L4938`), `run_adhoc_code` (`L4941-L4974`), `run` (`L5015-L5210`), and `run_local` (`L5688-L5785`).
  - `skills/dev-implementation/references/external-review-prompt.md` (`99` lines): `## Mandatory Dynamic Probing Rule` (`L56-L62`).
  - `skills/principal-review/references/principal-review-prompt.md` (`90` lines): `## Mandatory Dynamic Probing Rule` (`L43-L49`).
  - `skills/principal-review/SKILL.md` (`106` lines), `skills/cross-model-review/SKILL.md` (`128` lines), and `skills/dev-implementation/SKILL.md` (`341` lines, `4408` words — MUST remain `<= 4500` words): `L35-L72`, `L53-L73`, and `L295-L307`.
  - `scripts/verify.sh` (`821` lines): `SUITES` list (`L719-L725`).
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_run_external_review.py`, `tests/test_phase2a_validator_parity.py`, `tests/test_v142_review_contracts_and_title.py`, `tests/test_rpe_lifecycle_and_docs.py`, `tests/test_mrtr_docs_and_stage1_pointer_integration.py`, `tests/test_gfhs_end_to_end_acceptance.py`, `tests/test_fpg_governance_text.py`, `tests/test_fpg_english_only_text.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 95% branch coverage on `_stream_adhoc_verdict`, `_append_developer_note`, `cli_command("agy")`, `FINDING_UNBRACKETED`, and `collect_facts()` `effective_env` `Needs:` validation.

### BDD SCENARIOS

Covers: ERIF-HP-06, ERIF-HP-07, ERIF-EC-06, ERIF-ST-04, ERIF-AR-04, ERIF-FR-04

```gherkin
Scenario: [ERIF-HP-06] [Tier C - Integration] Standalone --doc and ad-hoc code reviews persist both .raw.log and full Phase A + Phase B triage .md under build/reviews/
Given a temporary git repository with two commits and a standalone RFC document "docs/rfc_sample.md" containing "# Sample RFC" and "## Overview"
When "run_external_review.py run --kind principal --doc docs/rfc_sample.md --base HEAD^ --cli codex" and "run_external_review.py run --base HEAD^ --cli codex" run with a fake "codex" binary emitting Phase A Red-Team fields and Phase B "[Minor] docs/rfc_sample.md:2 — tighten wording. Proposed: clarify" with "Verdict: PASS"
Then both commands exit with code 0, stream formatted triage output to stdout, create matching "*.raw.log" and "*.md" files under "<repo>/build/reviews/" containing "Position:", "Strongest-Objection:", and the Phase B findings table, and create zero "principal_review.md" or "review_results.md" files in "<repo>" or "<repo>/.devtool/epic/"

Scenario: [ERIF-HP-07] [Tier C - Integration] --developer-note threads across all 5 review entry points and agy prompts and --effort respect plan-mode and model suffixes
Given a temporary git repository with an epic "demo_epic", a passing "pr" receipt, and a standalone "docs/rfc.md", plus fake "codex", "agy", and local "ollama" server/CLI stubs capturing received prompts and argv
When "run_external_review.py run" executes across all 5 modes ("--kind principal --epic-dir", "--kind principal --doc", "--epic-dir", ad-hoc "--base HEAD^", and "--cli ollama") with "--developer-note 'Focus on lock ordering'", and "cli_command('agy', model, thinking)" is evaluated for "gemini-4-argon-high" ("high") vs "gemini-3.1-pro" ("high") vs "gemini-3.1-pro" ("none")
Then all 5 captured prompts contain "## Developer Special Instructions" followed by "Focus on lock ordering"
And both prompt templates preserve the exact heading "## Mandatory Dynamic Probing Rule" while instructing "agy --sandbox --mode plan" to use read-only static file tools instead of shell commands
And "agy" argv omits "--effort" for "gemini-4-argon-high" and when thinking is "none", and appends "--effort high" for non-suffixed "gemini-3.1-pro"

Scenario: [ERIF-EC-06] [Tier C - Integration] FINDING_UNBRACKETED parses unbracketed Severity path:locator em-dash lines without matching generic prose bullets
Given reviewer output containing "Important task_04.md:Requirement Analysis §1 — Stale reference to task_03. Proposed: update link" and "- Critical scripts/foo.py:42 – Missing lock release. Proposed: wrap in finally" alongside prose "- Important context: this is good documentation"
When "run_external_review.parse_findings()" parses the defect output under "CHANGES REQUIRED" and the prose-only output under "PASS", and "delta_round_context()" renders Round 2 delta instructions
Then "parse_findings()" extracts both unbracketed findings `("Important", "task_04.md:Requirement Analysis §1", ...)` and `("Critical", "scripts/foo.py:42", ...)` on the defect output, returns `[]` on the prose-only output, and "delta_round_context()" ends with the explicit finding-syntax and "Verdict: PASS | CHANGES REQUIRED" reminder

Scenario: [ERIF-ST-04] [Tier C - Integration] collect_facts constructs effective_env with kit_env, discloses redacted DB/port vars, and honors kit_env-populated task Needs
Given a temporary git repository with an epic HLD declaring "Integration results: python3 -c \"import os, pathlib; pathlib.Path('build/out.xml').write_text(os.environ['D3NEXUS_KIT'])\" -> build/out.xml", a task file declaring non-C2 "Needs" variable "D3NEXUS_KIT" plus a "# tier: C2" row needing "SIMULATOR_UDID", and caller environment exporting "DATABASE_URL=postgres://user:secret@localhost:5432/app" and "PORT=5432" with "D3NEXUS_KIT" unset in raw "os.environ"
When "run_external_review.collect_facts()" executes on the repository
Then "collect_facts()" populates "D3NEXUS_KIT" via "effective_env" ("kit_env"), does not require C2-only "SIMULATOR_UDID", runs the integration command to exit 0, and prints "info: [Pre-check env] effective:" to stderr with "DATABASE_URL=<set>" (never leaking "secret") and "PORT=5432"

Scenario: [ERIF-AR-04] [Tier C - Integration] scripts/verify.sh Section 53 registers all 5 ERIF suites and review/implementation SKILL.md docs stay under word caps and pass check_document.py
Given the repository's "scripts/verify.sh", "skills/principal-review/SKILL.md", "skills/cross-model-review/SKILL.md", "skills/dev-implementation/SKILL.md", and both review prompt templates
When Section "53" entries in "scripts/verify.sh" and markdown quality / word-count invariants are inspected and "bash scripts/verify.sh --static-only --quiet" executes
Then Section "53" registers all five "tests/test_erif_*_integration.py" suites with "tests/test_erif_e2e_acceptance_integration.py" marked smoke-eligible ("True")
And "skills/dev-implementation/SKILL.md" remains <= 4500 words, all modified markdown files pass "check_document.py" with 0 findings, and "verify.sh --static-only --quiet" exits with code 0

Scenario: [ERIF-FR-04] [Tier C - Integration] collect_facts raises two-arg PreconditionFailedError before spawning pytest when a required non-C2 task Verification Needs variable is unset in effective_env
Given a temporary git repository with an epic HLD declaring "Integration results: python3 -c \"open('build/ran.marker', 'w').write('1')\" -> build/out.xml" and ".devtool/epic/demo_epic/task_01_db.md" containing a non-C2 "TIER-C" row with "Needs" equal to "TEST_DATABASE_URL" while "TEST_DATABASE_URL" is absent from both "os.environ" and "kit_env"
When "run_external_review.collect_facts()" (or "run_external_review.py run --epic-dir demo_epic") executes
Then "PreconditionFailedError" is raised with `gate == "Task Verification Needs"` and `reason` naming "TEST_DATABASE_URL" (CLI exit code 2), and "build/ran.marker" is never created on disk
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_erif_e2e_acceptance_integration.py::test_erif_hp_06_doc_and_adhoc_reviews_persist_raw_log_and_triage_markdown` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_erif_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_run_external_review.py tests/test_phase2a_validator_parity.py tests/test_v142_review_contracts_and_title.py tests/test_rpe_lifecycle_and_docs.py tests/test_mrtr_docs_and_stage1_pointer_integration.py tests/test_gfhs_end_to_end_acceptance.py tests/test_fpg_governance_text.py tests/test_fpg_english_only_text.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py skills/dev-implementation/resources/scripts/run_external_review.py tests/test_erif_e2e_acceptance_integration.py && ruff format --check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py tests/test_erif_e2e_acceptance_integration.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/web-quality-check/resources/scripts/run_safe_node_test.py skills/web-quality-check/resources/scripts/check_test_memory_hygiene.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py skills/dev-implementation/resources/scripts/run_external_review.py tests/test_erif_e2e_acceptance_integration.py --ignore-missing-imports --follow-imports=silent && python3 skills/doc_quality_check/resources/scripts/check_document.py skills/dev-implementation/references/external-review-prompt.md skills/principal-review/references/principal-review-prompt.md skills/principal-review/SKILL.md skills/cross-model-review/SKILL.md skills/dev-implementation/SKILL.md && python3 skills/dev-implementation/resources/scripts/check_bdd_traceability.py plan --scenarios .devtool/epic/external_review_isolation_and_failover/bdd_scenarios.md --tasks .devtool/epic/external_review_isolation_and_failover/task_*.md && env VERIFY_SH_ACTIVE=1 bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/external-review-isolation-and-failover.xml tests/test_erif_worktree_and_bookkeeping_integration.py tests/test_erif_oauth_and_quota_preflight_integration.py tests/test_erif_runner_isolation_and_preflight_integration.py tests/test_erif_scope_and_revision_integration.py tests/test_erif_e2e_acceptance_integration.py` | exit 0; results build/test-results/external-review-isolation-and-failover.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Ad-hoc & `--doc` artifact persistence (`run_external_review.py`, `_stream_adhoc_verdict` `L3651-L3698`, `_finish_verdict` `L3852-L3890`)**:
  - Pass `out`, `err`, Red-Team fields (`position`, `strongest_objection`, `top_risks`), and `skipped_ledger` from `_finish_verdict()` (and `run_local()` when ad-hoc) into `_stream_adhoc_verdict()`.
  - Persist invocation-unique `build/reviews/<safe_slug>_<kind>_adhoc_<sha[:7]>_<utc_ts>_p<pid>.raw.log` and `build/reviews/<safe_slug>_<kind>_adhoc_<sha[:7]>_<utc_ts>_p<pid>.md` under `source_root / "build" / "reviews"` via atomic temp-file write + `os.replace()` so repeated or concurrent runs on the same SHA never overwrite earlier artifacts, including Phase A `Position:`, `Strongest-Objection:`, `Top-3-Risks:` and Phase B `Findings` table, and append footer lines `Saved raw review log: build/reviews/...` and `Saved triage report: build/reviews/...` to `stdout`. Never write `principal_review.md` or `review_results.md` in `source_root` or `.devtool/epic/` during `--doc` or ad-hoc runs (`test_run_external_review.py:1051-1086`).
- **`--developer-note` parity & `agy` plan-mode/`--effort` hygiene (`run_external_review.py`, `L1944-L1947`, `L2077-L2151`, `L3152-L3163`, `L4509-L5785`, plus prompt templates)**:
  - Extract `_append_developer_note(prompt: str, developer_note: str | None) -> str` appending `f"\n\n## Developer Special Instructions\n\n{note}\n"` when `(developer_note or "").strip()` is non-empty, and apply it across `run_principal()`, `run_principal_doc()`, `run()`, `run_adhoc_code()`, and `run_local()` (avoiding double-appending if already applied).
  - Keep the exact heading `## Mandatory Dynamic Probing Rule` in `skills/dev-implementation/references/external-review-prompt.md` (`L56`) and `skills/principal-review/references/principal-review-prompt.md` (`L43`), adding a qualification sentence that in plan-only / no-shell sandboxes (`agy --sandbox --mode plan`) reviewers perform equivalent read-only static file reads and AST/control-flow trace checks instead of running shell commands; mirror this note in `_render_diff_payload()` when `provider == "agy"`.
  - In `cli_command("agy", model, thinking_level)` (`L2133-L2135`) and `via_ag_run` (`L3152-L3163`), append `["--effort", effort]` **only** when `effort and effort.lower() != "none"` and `not re.search(r"-(?:light|low|medium|high|xhigh|extra-high)$", model_name, re.IGNORECASE)`.
- **`FINDING_UNBRACKETED`, delta reminder & `collect_facts()` `effective_env` `Needs:` (`LCD-3`, `run_external_review.py`, `L839-L848`, `L1085-L1106`, `L1493-L1511`, `L1671-L1859`, `L2380-L2394`, `L4651-L4803`)**:
  - Define `FINDING_UNBRACKETED = re.compile(r"^\s*(?:[-*+]|\d+[.)])?\s*\*{0,2}(Critical|Important|Minor)\*{0,2}(?:\s+[—–-]\s+|\s+)((?:[A-Za-z0-9_./-]+\.[A-Za-z0-9_]+|(?:bin|scripts|skills|tests|rules|hooks)/[A-Za-z0-9_./-]+):[^\n—–]+?)\s+[—–]\s+(\S.*)$")`, scanning lines outside code fences when bracketed `FINDING` does not match that line.
  - Append a 3-line finding/verdict syntax reminder (`[Critical|Important|Minor] <file>:<line> — <problem>. Proposed: <fix>` + `Verdict: PASS | CHANGES REQUIRED`) at the end of `delta_round_context()`.
  - Construct `effective_env` via `run_task_checks.kit_env(root, cmd_str)` layered with caller `os.environ` (unconditionally injecting `D3NEXUS_KIT` and `KIT_ROOT / "bin"` on `PATH` plus `_worktree_storage` tokens/Python project paths when present, while preserving explicit non-empty caller overrides) before checking `Needs:` and pass `env=effective_env` into `run_gate()`.
  - Before running non-empty `spec.results` in `collect_facts()`: print one `stderr` line `info: [Pre-check env] effective: ...` listing matching DB/port keys (`(?:^|_)(?:DB|DATABASE|POSTGRES|REDIS|PORT|HOST|URL|DSN)(?:_|$)`) with sensitive values (`URL`, `DSN`, `TOKEN`, `SECRET`, `KEY`, `PASS`) redacted to `<set>`; then validate both `spec.needs` and non-`C2` (`"# tier: C2"` not in `row.command`), non-`live`-exclusive task `Verification` `row.needs` variables parsed via `rows, _ = task_contract.parse_verification(task_text)` across `.devtool/epic/<epic_dir>/task_*.md` (excluding `*.vi.md`; skipping cleanly if zero `task_*.md` files exist) against `effective_env`, raising two-argument `PreconditionFailedError("Task Verification Needs", f"missing required task Needs env variable(s): {', '.join(missing)}")` (`run_external_review.py:920`) when any required variable is unset/empty.
- **Skill docs & `scripts/verify.sh` Section `"53"`**:
  - Add concise 1–2 sentence notes on detached `review_worktree`, `--new-revision`, `build/reviews/` `--doc`/ad-hoc persistence, `Needs:` / `effective_env` preflight, and `EXIT_CANDIDATES_EXHAUSTED` quota `resets=` / `5H` wait guidance in `skills/principal-review/SKILL.md`, `skills/cross-model-review/SKILL.md`, and `skills/dev-implementation/SKILL.md` (keeping `skills/dev-implementation/SKILL.md` strictly `<= 4470` words, under its `4500`-word cap, preserving all pinned tokens, and never writing unguarded `.vi.md` strings in `skills/**/*.md`).
  - Under `# 53. External Review Isolation and Failover suites` in `scripts/verify.sh` (`L725`):
    - `("53", "pytest", "tests/test_erif_worktree_and_bookkeeping_integration.py", 20, False),`
    - `("53", "pytest", "tests/test_erif_oauth_and_quota_preflight_integration.py", 20, False),`
    - `("53", "pytest", "tests/test_erif_runner_isolation_and_preflight_integration.py", 25, False),`
    - `("53", "pytest", "tests/test_erif_scope_and_revision_integration.py", 20, False),`
    - `("53", "pytest", "tests/test_erif_e2e_acceptance_integration.py", 20, True),`

## Definition of Done

- [x] Standalone `--doc` and ad-hoc code reviews persist `.raw.log` and `.md` triage reports under `build/reviews/` without touching root or `.devtool/epic/` files (V2, V3) — exit 0, 16 passed (V2), 166 passed (V3)
- [x] `--developer-note` threads across all 5 review modes, `agy` prompts preserve `## Mandatory Dynamic Probing Rule` with plan-mode static guidance, and `agy` `--effort` respects effort-suffixed models and `none` (V2, V3) — exit 0, 16 passed (V2), 166 passed (V3)
- [x] `FINDING_UNBRACKETED` parses unbracketed `<path>:<locator> — <problem>` findings without false positives on prose bullets, `delta_round_context()` ends with the format reminder, and `collect_facts()` enforces `effective_env` (`kit_env`) + redacted DB/port disclosure + non-`C2` task `Needs:` preflight (V2, V3) — exit 0, 16 passed (V2), 166 passed (V3)
- [x] `principal-review/SKILL.md`, `cross-model-review/SKILL.md`, `dev-implementation/SKILL.md` (`<= 4500` words), and prompt templates pass `check_document.py` and governance/English-only suites, and Section `"53"` of `scripts/verify.sh` registers all 5 `tests/test_erif_*_integration.py` suites (V2, V3, V4) — exit 0, 4439 words, 0 doc findings
- [x] `ruff check`, `ruff format --check`, `mypy`, `check_document.py`, `check_bdd_traceability.py plan`, and `verify.sh --static-only` pass across all Allowed files and manifest targets (V4) — exit 0
- [x] All 25 epic BDD scenarios pass with a fresh JUnit XML report at `build/test-results/external-review-isolation-and-failover.xml` (V5) — exit 0, 66 passed, 25/25 scenarios covered

## Dependencies & Blockers

- Blocked by [Task 01](../../epic/external_review_isolation_and_failover/task_01_detached_review_workspace_and_ledger_bookkeeping.md), [Task 02](../../epic/external_review_isolation_and_failover/task_02_oauth_401_quota_failover_and_failure_patterns.md), [Task 03](../../epic/external_review_isolation_and_failover/task_03_detached_runner_signals_startup_timeout_and_preflight.md), and [Task 04](../../epic/external_review_isolation_and_failover/task_04_principal_autobase_disclaimer_guard_and_new_revision.md).

## References & Rollback

- Reference HLD: [external_review_isolation_and_failover.md](../../epic/external_review_isolation_and_failover/external_review_isolation_and_failover.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/run_external_review.py`, `skills/dev-implementation/references/external-review-prompt.md`, `skills/principal-review/references/principal-review-prompt.md`, `skills/principal-review/SKILL.md`, `skills/cross-model-review/SKILL.md`, `skills/dev-implementation/SKILL.md`, and `scripts/verify.sh`; delete `tests/test_erif_e2e_acceptance_integration.py`.
