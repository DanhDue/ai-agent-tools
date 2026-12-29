---
id: "task_06_ruff_config_changelog_helper_and_verify_anchors"
status: "done"
priority: "high"
assignee: null
epic: "obs_batch3_code_fixes"
dueDate: null
created: "2026-12-29T08:35:00+07:00"
modified: "2026-12-29T03:14:29Z"
completedAt: "2026-12-29T03:14:29Z"
labels: ["quality-gate", "testing", "tooling"]
order: "06"
review_tier: "full"
---

# Task 06: Root Ruff Config, Changelog Helper and Cross-File Verify Anchors

## Epic Reference

- **HLD**: [obs_batch3_code_fixes.md](../../epic/obs_batch3_code_fixes/obs_batch3_code_fixes.md)
- **Source Spec**: [2026-12-28-obs-batch3-code-fixes-design.md](../../epic/obs_batch3_code_fixes/2026-12-28-obs-batch3-code-fixes-design.md)
- **BDD Suite**: [bdd_scenarios.md](../../epic/obs_batch3_code_fixes/bdd_scenarios.md)
- **Observations**: `#2559`, `#2586`, `#2617`

## Requirement Analysis

1. **`#2559` — Deterministic kit-root `ruff.toml` & `setup_quality_check` warning:**
   - Add tracked `ruff.toml` at repository root pinning `line-length = 88`, `target-version = "py311"`, `[lint] select = ["E4", "E7", "E9", "F"]` (strict for production code), and `[lint.per-file-ignores]` isolating the pre-existing legacy baseline (`"tests/**/*.py" = ["E402", "F401", "E731", "E741"]` and `"skills/dev-implementation/resources/scripts/generate_smoke_checklist.py" = ["E402"]`) so `ruff check` and `ruff format --check` produce identical, host-independent results without churning 39 out-of-scope files.
   - Update `skills/setup_quality_check/resources/scripts/scaffold_quality_manifest.py` (and add one concise bullet in `skills/setup_quality_check/SKILL.md`) to emit a clear warning when scaffolding a Python provider using `ruff` in a repository lacking `ruff.toml`, `.ruff.toml`, or `[tool.ruff]` in `pyproject.toml`.
2. **`#2586` — Shared `CHANGELOG.md` entry lookup helper & design checklist:**
   - Create `tests/_changelog_helper.py` exposing `changelog_entry_for_tokens(changelog_text, tokens)` (or `changelog_section_containing(changelog_text, marker)`) that returns the `## ...` section containing the epic's entry whether the heading is `## Unreleased` or a released version heading `## X.Y.Z`.
   - Migrate the 6 existing tests pinning `"## Unreleased"` (`test_dtf_end_to_end_integration.py`, `test_gpr_end_to_end_integration.py`, `test_lfwh_e2e_acceptance.py`, `test_mrtr_docs_and_stage1_pointer_integration.py`, `test_rvi_end_to_end_integration.py`, `test_vlh_e2e_acceptance.py`) to call `tests/_changelog_helper.py` without weakening any token assertions.
   - Add a concise reminder to `skills/dev-designer/references/design-grounding-checklists.md` that acceptance tests reading `CHANGELOG.md` must pass both under `## Unreleased` and after release rename.
3. **`#2617` — Cross-file `path.md#anchor` verification in `scripts/verify.sh` & OB3 suite registration:**
   - Extend `sec_3` in `scripts/verify.sh` (L174-L198) to validate `#fragment` anchors on relative cross-file Markdown links using the exact same heading normalizer function as `sec_4` (`h.lower(); re.sub(r'[^\w\s-]', '', h); '#' + h.replace(' ', '-')`, stripping code fences).
   - Register all 6 new OB3 integration test files in `scripts/verify.sh` `SUITES` under section `73` (`# 73. Batch 3 Observations: Targeted Code Fixes suites`).

## Impact Analysis & Blast Radius

- `ruff.toml` (new, repo root)
- `skills/setup_quality_check/resources/scripts/scaffold_quality_manifest.py` (L670-L720 & scaffold execution summary: warn when ruff config missing in target Python repo)
- `skills/setup_quality_check/SKILL.md` (add 1-line ruff config warning note)
- `tests/_changelog_helper.py` (new)
- `skills/dev-designer/references/design-grounding-checklists.md` (add `#2586` CHANGELOG release-rename checklist item)
- `tests/test_dtf_end_to_end_integration.py` (L595-L615), `tests/test_gpr_end_to_end_integration.py` (L135-L155), `tests/test_lfwh_e2e_acceptance.py` (L345-L365), `tests/test_mrtr_docs_and_stage1_pointer_integration.py` (L445-L468), `tests/test_rvi_end_to_end_integration.py` (L280-L300), `tests/test_vlh_e2e_acceptance.py` (L498-L525)
- `scripts/verify.sh` (L174-L220: `sec_3` cross-file `#anchor` check sharing `sec_4` heading normalizer; L1015-L1020: section 73 OB3 suite entries)
- Downstream regression suites: `skills/setup_quality_check/resources/scripts/test_scaffold_quality_manifest.py`, the 6 migrated CHANGELOG integration suites, and `bash scripts/verify.sh --static-only --quiet`.

## Files

Allowed files:
- `ruff.toml` (new)
- `skills/setup_quality_check/resources/scripts/scaffold_quality_manifest.py`
- `skills/setup_quality_check/SKILL.md`
- `tests/_changelog_helper.py` (new)
- `skills/dev-designer/references/design-grounding-checklists.md`
- `tests/test_dtf_end_to_end_integration.py` (amend) — migrate ad-hoc `## Unreleased` heading lookup to shared `tests/_changelog_helper.py` (`#2586`) without weakening assertions
- `tests/test_gpr_end_to_end_integration.py` (amend) — migrate ad-hoc `## Unreleased` heading lookup to shared `tests/_changelog_helper.py` (`#2586`) without weakening assertions
- `tests/test_lfwh_e2e_acceptance.py` (amend) — migrate ad-hoc `## Unreleased` heading lookup to shared `tests/_changelog_helper.py` (`#2586`) without weakening assertions
- `tests/test_mrtr_docs_and_stage1_pointer_integration.py` (amend) — migrate ad-hoc `## Unreleased` heading lookup to shared `tests/_changelog_helper.py` (`#2586`) without weakening assertions
- `tests/test_rvi_end_to_end_integration.py` (amend) — migrate ad-hoc `## Unreleased` heading lookup to shared `tests/_changelog_helper.py` (`#2586`) without weakening assertions
- `tests/test_vlh_e2e_acceptance.py` (amend) — migrate ad-hoc `## Unreleased` heading lookup to shared `tests/_changelog_helper.py` (`#2586`) without weakening assertions, and add targeted `# type: ignore[attr-defined]` at line 454 for `mypy` `V6` compatibility
- `scripts/verify.sh`
- `tests/test_ob3_quality_and_changelog_integration.py` (new)

Read-only context:
- `skills/setup_quality_check/resources/scripts/test_scaffold_quality_manifest.py`
- `.agents/quality/python-quality.json`
- `CHANGELOG.md`

## Decisions Already Made

- **New contract (`#2559`)**: Root `ruff.toml` specifies `line-length = 88`, `target-version = "py311"`, and `[lint]` with `select = ["E4", "E7", "E9", "F"]` kept strict for production code, plus `[lint.per-file-ignores]` isolating pre-existing out-of-scope baseline violations: `"tests/**/*.py" = ["E402", "F401", "E731", "E741"]` and `"skills/dev-implementation/resources/scripts/generate_smoke_checklist.py" = ["E402"]`, accompanied by an inline TOML comment explaining legacy baseline isolation so `ruff check` is 100% host-independent without churning 39 out-of-scope files. Verify `HOME=/tmp/... ruff check` and `ruff format --check` over `.agents/quality/python-quality.json` paths both exit `0`.
- **Mid-Stage-3 Amendment (`tests/test_vlh_e2e_acceptance.py:454`)**: Authorize a targeted `# type: ignore[attr-defined]` comment on `check_tasks.parse_gate_ledger_entries(repo)` at line 454 (file already in `Allowed files`) because static `mypy` resolves `import check_tasks` to the thin wrapper `scripts/check_tasks.py` instead of `skills/check-tasks/resources/scripts/check_tasks.py`; all runtime assertions must remain completely unchanged.
- **New contract (`#2586`)**: `tests/_changelog_helper.py` parses `## <heading>` sections of `CHANGELOG.md` and returns the section matching a required token/heading predicate regardless of whether the heading is `Unreleased` or a semantic version number.
- **Source (`scripts/verify.sh:174-216`)**: `sec_3` parses relative Markdown links `](path.md#anchor)` (excluding `http://`, `https://`, `mailto:`, `<` placeholders, and fenced code blocks), verifies the target file exists, and when `#anchor` is present checks it against target headings normalized via the exact `sec_4` formula (`h.lower(); re.sub(r'[^\w\s-]', '', h); '#' + h.replace(' ', '-')`).
- **Source (`scripts/verify.sh:1015-1018`)**: Append `# 73. Batch 3 Observations: Targeted Code Fixes suites` with all 6 `tests/test_ob3_*_integration.py` tuples.

### BDD SCENARIOS

Covers: OB3-HP-06, OB3-AR-02, OB3-FR-03

```gherkin
Scenario: [OB3-HP-06] [Tier C - Integration] Kit root ruff.toml pins deterministic lint settings and shared changelog helper survives release rename
  Given the tracked ruff.toml at repository root in an isolated HOME with no user ruff config
  When ruff check and ruff format --check run against the registered Python scope and tests/_changelog_helper.py searches CHANGELOG.md
  Then ruff exits 0 using line-length 88 and E4/E7/E9/F rules identically across isolated and host HOME
  And the shared changelog helper locates the epic entry whether its heading is "## Unreleased" or a version heading "## 1.50.0"

Scenario: [OB3-AR-02] [Tier C - Integration] scripts/verify.sh sec_3 validates cross-file path.md#anchor links using the shared sec_4 heading normalizer
  Given a skill Markdown file linking to another Markdown file with a #fragment anchor
  When the target heading exists sec_3 passes using the identical heading normalizer as sec_4
  And when the target #fragment does not match any heading in the target file sec_3 fails with a non-zero exit code

Scenario: [OB3-FR-03] [Tier C - Integration] setup_quality_check warns when scaffolding Python ruff provider in a repo without ruff config
  Given a Python repository with no ruff.toml, .ruff.toml, or [tool.ruff] section in pyproject.toml
  When scaffold_quality_manifest.py scaffolds python-quality.json with ruff capabilities
  Then it prints a clear warning advising the user to commit a project ruff.toml so lint does not depend on host config
```

## Verification

| ID | Phase | Command | Expect | Needs |
|---|---|---|---|---|
| V1 | RED | `python3 -m pytest -q --tb=short tests/test_ob3_quality_and_changelog_integration.py::test_ob3_hp_06_ruff_toml_and_changelog_helper` | exit 1; contains "FAILED" | — |
| V2 | RED | `python3 -m pytest -q --tb=short tests/test_ob3_quality_and_changelog_integration.py::test_ob3_ar_02_verify_sh_cross_file_anchors` | exit 1; contains "FAILED" | — |
| V3 | RED | `python3 -m pytest -q --tb=short tests/test_ob3_quality_and_changelog_integration.py::test_ob3_fr_03_scaffold_warns_missing_ruff_config` | exit 1; contains "FAILED" | — |
| V4 | GREEN | `python3 -m pytest -q --tb=short tests/test_ob3_quality_and_changelog_integration.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short skills/setup_quality_check/resources/scripts/test_scaffold_quality_manifest.py tests/test_dtf_end_to_end_integration.py tests/test_gpr_end_to_end_integration.py tests/test_lfwh_e2e_acceptance.py tests/test_mrtr_docs_and_stage1_pointer_integration.py tests/test_rvi_end_to_end_integration.py tests/test_vlh_e2e_acceptance.py && bash scripts/verify.sh --static-only --quiet` | exit 0; contains "PASS" | — |
| V6 | TIER-B | `ruff format --check skills/setup_quality_check/resources/scripts/scaffold_quality_manifest.py tests/_changelog_helper.py tests/test_ob3_quality_and_changelog_integration.py tests/test_dtf_end_to_end_integration.py tests/test_gpr_end_to_end_integration.py tests/test_lfwh_e2e_acceptance.py tests/test_mrtr_docs_and_stage1_pointer_integration.py tests/test_rvi_end_to_end_integration.py tests/test_vlh_e2e_acceptance.py && ruff check skills/setup_quality_check/resources/scripts/scaffold_quality_manifest.py tests/_changelog_helper.py tests/test_ob3_quality_and_changelog_integration.py tests/test_dtf_end_to_end_integration.py tests/test_gpr_end_to_end_integration.py tests/test_lfwh_e2e_acceptance.py tests/test_mrtr_docs_and_stage1_pointer_integration.py tests/test_rvi_end_to_end_integration.py tests/test_vlh_e2e_acceptance.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/web-quality-check/resources/scripts/run_safe_node_test.py skills/web-quality-check/resources/scripts/check_test_memory_hygiene.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py skills/setup_quality_check/resources/scripts/scaffold_quality_manifest.py tests/_changelog_helper.py tests/test_ob3_quality_and_changelog_integration.py tests/test_dtf_end_to_end_integration.py tests/test_gpr_end_to_end_integration.py tests/test_lfwh_e2e_acceptance.py tests/test_mrtr_docs_and_stage1_pointer_integration.py tests/test_rvi_end_to_end_integration.py tests/test_vlh_e2e_acceptance.py --ignore-missing-imports --follow-imports=silent && bash -n scripts/verify.sh` | exit 0 | — |
| V7 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ob3_quality_and_changelog_integration.py --junitxml=build/test-results/task_06_ob3.xml` | exit 0; results build/test-results/task_06_ob3.xml | — |

## Stop and Report If

- Any file outside `Allowed files` needs to be edited to make tests pass.
- Adding root `ruff.toml` (with the authorized legacy baseline `[lint.per-file-ignores]`) causes `ruff check` or `ruff format --check` to fail on any existing file in `.agents/quality/python-quality.json`.
- `bash scripts/verify.sh --static-only --quiet` reports any broken cross-file anchor in `skills/` or `rules/`.
- Any migrated CHANGELOG test loses coverage of an existing token assertion.
- Verification requires raising a size cap or weakening an existing assertion.

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/obs_batch3_code_fixes/task_01_profile_masking_exposure_and_rebind.md), [Task 02](../../epic/obs_batch3_code_fixes/task_02_external_review_delta_needs_sandbox_and_dirty.md), [Task 03](../../epic/obs_batch3_code_fixes/task_03_dispatch_auth_expired_and_auto_memory.md), [Task 04](../../epic/obs_batch3_code_fixes/task_04_companion_contracts_backpressure_and_runner_quota.md), [Task 05](../../epic/obs_batch3_code_fixes/task_05_red_holdback_condition5_brief_and_sweep.md)

## Definition of Done

- [x] Root `ruff.toml` pins deterministic ruff rules and `scaffold_quality_manifest.py` warns when a Python repo lacks ruff config (V1, V3, V4, V5, V7) — V1/V3 RED exit 1, V4 exit 0 (3 passed), V5 exit 0 (68 passed + static PASS), V7 exit 0 (3 passed, junitxml fresh)
- [x] `tests/_changelog_helper.py` resolves CHANGELOG entries under both `## Unreleased` and version headings, and all 6 pinned tests are migrated without losing assertions (V1, V4, V5, V7) — V1 RED exit 1, V4 exit 0 (3 passed), V5 exit 0 (68 passed), V7 exit 0 (3 passed, junitxml fresh)
- [x] `scripts/verify.sh` `sec_3` validates cross-file `path.md#anchor` links using `sec_4`'s heading normalizer and registers all 6 OB3 suites under section 73 (V2, V4, V5, V6, V7) — V2 RED exit 1, V4 exit 0 (3 passed), V5 exit 0 (`PASS — safe to publish`), V6 exit 0 (`bash -n`), V7 exit 0 (3 passed)
- [x] Regression suites, static verify gate, and TIER-B ruff/bash checks pass cleanly (V5, V6) — V5 exit 0 (68 passed; `PASS — safe to publish`), V6 exit 0 (9 formatted, ruff clean, mypy 22 files clean, `bash -n` ok)
- [ ] Human review of Batch 3 code fixes completes (Gate 5)
