---
id: "task_01_model_family_and_critic_priority"
status: "done"
priority: "high"
assignee: null
epic: "design_time_risk_prompts"
dueDate: null
created: "2026-12-13T23:55:00+07:00"
modified: "2026-12-13T19:40:04Z"
completedAt: "2026-12-13T19:40:04Z"
labels: ["config", "contract"]
order: "a01"
review_tier: "full"
---

# Task 01: Model Family, Critic Priority and the dev-config Critic Surface

Epic: [design_time_risk_prompts](design_time_risk_prompts.md)

## Requirement Analysis

No artefact says which model family wrote a design, and the review settings cannot name the accounts a critic may spend. This task adds the family derivation, the optional catalogue key `family`, the setting `review.critic_priority`, the candidate selection that the review runner and `dev-config` both use, and the `dev-config` output that shows them. It adds no `critic` persona and no on/off switch.

## Files

Allowed files:
- `scripts/persona_config.py`
- `scripts/dev_config.py`
- `skills/dev-config/SKILL.md`
- `skills/dev-config/references/critic-settings.md` (new)
- `tests/test_dtrp_model_family_and_critic_priority_integration.py` (new)

Read-only context:
- `.devtool/epic/design_time_risk_prompts/design_time_risk_prompts.md`
- `.devtool/epic/design_time_risk_prompts/bdd_scenarios.md`
- `scripts/personas.default.json`
- `tests/test_urc_dev_config_cli.py`
- `tests/test_urc_persona_review_config.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Candidate selection lives in `persona_config.py`, beside the review configuration it reads, so `dev-config` and `run_external_review.py` (Task 09) print the same answer from one function.
- Every addition is a new function, a new optional key, a new column at the end of a table, a new line or a new JSON key. No existing output line changes.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/persona_config.py` (1660 lines): `_ALLOWED_REVIEW_KEYS` (L94-L96), `ReviewProviderBinding` (L178-L189), `ResolvedReviewConfig` (L191-L209), `_validate_review_priority` (L349-L369), `_validate_review_section` (L437-L530), `_merge_review_section` (L561-L590), `_validate_model_entry` (L655-L688), `resolve_review_config` (L1211-L1378); new `MODEL_FAMILIES`, `derive_model_family`, `model_family_for`, `CriticCandidate`, `critic_candidates`.
  - `scripts/dev_config.py` (3084 lines): `_serialize_review_config` and `_print_review_summary` (L186-L229), `cmd_status` (L413-L505), `cmd_models` and `cmd_models_add` (L506-L637), `cmd_review_status` and `cmd_review_priority` (L1173-L1227), review parser (L2593-L2637), `_dispatch_args` (L2787-L3015); new `cmd_review_critic_priority`.
  - `tests/test_dtrp_model_family_and_critic_priority_integration.py` (new).
- **Downstream Callers**: `tests/test_urc_dev_config_cli.py`, `tests/test_urc_persona_review_config.py`, `tests/test_fpg_persona_config.py`, `tests/test_phase1a_review_and_streaming.py`, `tests/test_trc_persona_limits.py`, `tests/test_urc_end_to_end_acceptance.py`, `tests/test_assistant_orchestrator_handoff.py`, `tests/test_agy_effortless_models.py`, `tests/test_urc_external_review_integration.py`, `tests/test_rpe_lifecycle_and_docs.py`.
- **Cross-Platform Bridges**: `critic_candidates`, `model_family_for` and `CriticCandidate`, imported by Tasks 03, 06 and 09; the `Critic eligible:` line of `dev-config review`.
- **Target Coverage Threshold**: each family rule, each rejection of `review.critic_priority`, both order sources and the empty candidate list have a test.

### BDD SCENARIOS

Covers: DTRP-HP-05, DTRP-HP-06, DTRP-EC-09, DTRP-EC-10, DTRP-EC-11

```gherkin
Scenario: [DTRP-HP-05] [Tier C - Integration] dev-config shows model families and the derived critic line
Given the kit default catalogue, the review settings and "ai_architect_reviewer" bound to the alias "claude-opus"
When "dev_config.py models --json", "dev_config.py review" and "dev_config.py status --json" run
Then the "models" entry "claude-opus" has "family" equal to "anthropic", "codex-gpt" has "openai" and "argon" has "google"
And "review" prints the line "Critic eligible: codex, agy (design family: anthropic; derived: reverse of review priority)"
And the "status" payload has "critic.eligible" equal to ["codex", "agy"] and its "personas" object has exactly the keys "ai_architect_reviewer", "orchestrator" and "programmer"

Scenario: [DTRP-HP-06] [Tier C - Integration] An explicit critic priority is stored, shown and reset
Given the review settings and an agy pool that holds the profile "poolA"
When "dev_config.py review critic-priority agy:poolA,codex --scope global" runs
Then it exits with code 0 and the global layer holds "review.critic_priority" equal to ["agy:poolA", "codex"]
And "dev_config.py review" prints the line "Critic eligible: agy:poolA, codex (design family: anthropic; explicit, global)"
When "dev_config.py review critic-priority --reset --scope global" runs
Then the global layer has no "critic_priority" key and "dev_config.py review" prints the derived line of DTRP-HP-05

Scenario: [DTRP-EC-09] [Tier A - Unit] Model identifiers map to families by name
Given the identifiers "claude-opus-5-5", "opus", "claude-fable-5-2", "gpt-6.1-sol", "gemini-4-hydrogen-xhigh", "qwen38-reviewer:latest" and "zeta-9"
When "derive_model_family" is called on each
Then the results are "anthropic", "anthropic", "anthropic", "openai", "google", "local" and None
And "model_family_for" returns "google" for the alias "argon" of the kit default catalogue and "local" for an alias whose entry sets "family" to "local"

Scenario: [DTRP-EC-10] [Tier C - Integration] Malformed critic priorities are rejected and store nothing
Given the review settings with no "critic_priority"
When "dev_config.py review critic-priority gemini,codex" runs and then "dev_config.py review critic-priority codex:work" runs
Then each exits with code 1, stderr of the first names "gemini", stderr of the second states that a profile suffix is accepted for agy only, and no layer holds "critic_priority"

Scenario: [DTRP-EC-11] [Tier A - Unit] Critic candidates follow the family rule and the reverse order
Given the review settings
When "critic_candidates" is called with design families ["anthropic"], then ["google"], then [], then ["anthropic"] with "exclude_provider" "codex"
Then the provider lists are ["codex", "agy"], ["kiro", "claude", "codex"], [] and ["agy"]
And the notices of the first call name "kiro" and "claude" as sharing the design family
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_model_family_and_critic_priority_integration.py::test_dtrp_ec_09_model_identifiers_map_to_families_by_name` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_model_family_and_critic_priority_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_urc_dev_config_cli.py tests/test_urc_persona_review_config.py tests/test_fpg_persona_config.py tests/test_phase1a_review_and_streaming.py tests/test_trc_persona_limits.py tests/test_urc_end_to_end_acceptance.py tests/test_assistant_orchestrator_handoff.py tests/test_agy_effortless_models.py tests/test_urc_external_review_integration.py tests/test_rpe_lifecycle_and_docs.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/persona_config.py scripts/dev_config.py tests/test_dtrp_model_family_and_critic_priority_integration.py && ruff format --check scripts/persona_config.py tests/test_dtrp_model_family_and_critic_priority_integration.py && mypy scripts/persona_config.py scripts/dev_config.py tests/test_dtrp_model_family_and_critic_priority_integration.py --ignore-missing-imports --follow-imports=silent && python3 "$D3NEXUS_KIT/skills/doc_quality_check/resources/scripts/check_document.py" skills/dev-config/SKILL.md skills/dev-config/references/critic-settings.md` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dtrp-task-01.xml tests/test_dtrp_model_family_and_critic_priority_integration.py` | exit 0; results build/test-results/dtrp-task-01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/persona_config.py`)**: `_ALLOWED_REVIEW_KEYS` lists the accepted keys of the `review` section; `_validate_review_priority` validates `provider_priority` against `REVIEW_PRIORITY_PROVIDERS`; `_merge_review_section` merges the layers; `ResolvedReviewConfig` is a frozen dataclass that carries `provider_priority`, the provider bindings (`ReviewProviderBinding` with `provider`, `model`, `model_id`, `effort`, `host`, `source`) and `sources`. Every validation error is a `PersonaConfigError`. `_PROFILE_NAME_RE` is the accepted shape of an agy profile name.
- **Source (`scripts/dev_config.py`)**: `main` maps `PersonaConfigError` to exit code 1. The review sub-parser is `review_sub` with `dest="review_action"` and the actions `status`, `priority`, `set`, `thresholds`, `reset`. `cmd_models` prints the header `Alias CLI PATH Pool Efforts Used By` (L587). The file does not pass `ruff format --check` at HEAD; do not reformat it.
- **New contract — families**: `MODEL_FAMILIES = ("anthropic", "openai", "google", "local")`. `derive_model_family(model_id: str) -> str | None` lower-cases the identifier and returns the first match: `anthropic` when it contains `claude`, `opus`, `sonnet`, `haiku`, `fable` or `mythos`; `openai` when it starts with `gpt`, `o1`, `o3` or `o4`, or contains `codex`; `google` when it contains `gemini`; `local` when it contains `qwen`, `gemma`, `llama` or a `:`; otherwise `None`. `model_family_for(identifier: str, models: Mapping[str, Any]) -> str | None` resolves, in order: a catalogue alias (its `family`, else derived from its `id`); a catalogue entry that sets `family` and whose `id`, with any of its efforts substituted, equals the identifier; then `derive_model_family(identifier)`.
- **New contract — catalogue**: a catalogue entry accepts the optional key `family`, validated against `MODEL_FAMILIES` in `_validate_model_entry`. `models add` accepts `--family <family>`. `models` prints a `Family` column after `Used By` and a `family` key per JSON entry; an entry with no family shows `unknown` and adds one warning line. `scripts/personas.default.json` is not edited.
- **New contract — setting**: `review.critic_priority` is a list of entries `<provider>` or `agy:<profile>`. The provider is one of `REVIEW_PRIORITY_PROVIDERS`; a `:<profile>` suffix is accepted for `agy` only and must match `_PROFILE_NAME_RE`; duplicates and an empty list are rejected. `_ALLOWED_REVIEW_KEYS` gains `critic_priority`; `_merge_review_section` merges it as it merges `provider_priority`; `ResolvedReviewConfig` gains `critic_priority: tuple[str, ...] = ()` as its last field and `sources["critic_priority"]`, whose value is the layer name or `derived` when the key is unset.
- **New contract — candidates**: `@dataclass(frozen=True) class CriticCandidate` with `provider: str`, `profile: str | None`, `model_id: str`, `family: str`. `critic_candidates(review_cfg, models, design_families, *, exclude_provider=None) -> tuple[list[CriticCandidate], list[str]]` returns the ordered candidates and the notices. With an explicit list it walks the entries in order and ignores `exclude_provider`. Without one it walks `review_cfg.provider_priority` reversed and drops `exclude_provider`. In both modes a candidate is dropped, with a notice that names it and the reason, when the family of its binding's `model_id` is `None` or is in `design_families`. An empty `design_families` yields no candidate. The function does not read the agy pool or any quota.
- **New contract — commands**: `review critic-priority <entry>[,<entry>...] [--scope global|project]` stores the list in that layer; `review critic-priority --reset [--scope ...]` removes the key. A profile that is not in the agy pool is stored and a warning is printed. An entry whose family equals the family of the current `ai_architect_reviewer` binding prints a warning. A malformed list is a `PersonaConfigError`: exit code 1 and nothing is stored.
- **New contract — critic line**: `review` and `status` print one line after the review summary and add a `critic` object to their JSON payload with the keys `design_family`, `eligible` (list of entries, `agy:<profile>` for an entry with a profile), `order_source` (`derived` or `explicit`) and `source` (`derived`, or the layer that holds the list). The design family is that of the current `ai_architect_reviewer` binding. The three forms of the line are exactly: `Critic eligible: codex, agy (design family: anthropic; derived: reverse of review priority)`, `Critic eligible: agy:hoangcongtam690, codex (design family: anthropic; explicit, global)` and `Critic eligible: none (design family: anthropic) — no provider outside the design family`. A warning is appended to the payload's `warnings` when no provider is eligible, or when the first critic entry is also the first entry of `provider_priority`. The `personas` object of `status` keeps exactly its three keys.
- **New contract — docs**: `skills/dev-config/SKILL.md` gains at most three lines: the command `review critic-priority` and a link to `references/critic-settings.md`. The reference file explains the four families, the derived order, how to name agy accounts, and the two warnings.
- **Live-store sentinel**: the first test of the new file asserts that `persona_config.get_real_home()` resolves inside `tmp_path` before any layer is written, and every `dev_config.py` subprocess receives `HOME` and `REAL_HOME` inside `tmp_path`. Follow the isolation pattern of `tests/test_urc_dev_config_cli.py`.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_dtrp_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[DTRP-EC-09] [Tier A - Unit]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [x] `derive_model_family` and `model_family_for` return the families of DTRP-EC-09, including the catalogue `family` override (V2) — exit 0, 56 passed
- [x] `critic_candidates` returns the four candidate lists of DTRP-EC-11 with the notices for the dropped providers (V2) — exit 0, 56 passed
- [x] `review critic-priority` stores, shows and resets the list in both scopes and rejects the malformed lists with exit code 1 (V2) — exit 0, 56 passed
- [x] `models`, `review` and `status` show the family and the critic line in text and JSON, and `status` keeps exactly three persona keys (V2) — exit 0, 56 passed
- [x] The live-store sentinel passes before any layer is written (V2) — exit 0, 56 passed
- [x] Every existing `dev-config` and review-configuration suite passes (V3) — exit 0, 201 passed
- [x] Lint, type and document checks pass (V4) — exit 0, ruff 0 findings, mypy 3 files clean, check_document 2 documents 0 findings
- [x] The assigned scenarios pass with a fresh JUnit report (V5) — exit 0, 56 passed, build/test-results/dtrp-task-01.xml

## Dependencies & Blockers

- None.

## References & Rollback

- Reference HLD: [design_time_risk_prompts.md](design_time_risk_prompts.md)
- Rollback: Revert `scripts/persona_config.py`, `scripts/dev_config.py` and `skills/dev-config/SKILL.md`; delete `skills/dev-config/references/critic-settings.md` and `tests/test_dtrp_model_family_and_critic_priority_integration.py`.
