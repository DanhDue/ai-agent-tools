---
id: "task_08_docs_registry_and_acceptance"
status: "todo"
priority: "high"
assignee: null
epic: "gate4_throughput"
dueDate: null
created: "2026-12-01T17:30:00+07:00"
modified: "2026-12-01T17:30:00+07:00"
completedAt: null
labels: ["documentation", "acceptance"]
order: "a08"
---

# Task 08: Documentation, Consumer Speed Guide and Epic Acceptance

Epic: [gate4_throughput](../epic/gate4_throughput/gate4_throughput.md)

## Requirement Analysis

Document what the epic changed for the people and agents who configure quality gates: the fail-fast
rule, `--no-fail-fast`, `capability_cache`, and per-capability web steps in the `quality_check`
skill; the new manifest key in `setup_quality_check`; and a speed guide with one section per
consumer repository (`D3Nexus`, `lyrics-sync`, `nexus`, `android_digital_wallet`,
`ios_digital_wallet`) giving the measured or configuration-based recommendation for each. Add the
release note that repository-local manifest key whitelists must accept `capability_cache`, and close
the epic with acceptance tests over the kit manifest and the documents (`[SE-10]`).

## Files

Allowed files:
- `skills/quality_check/SKILL.md`
- `skills/quality_check/references/gate4-speed-guide.md` (new)
- `skills/setup_quality_check/SKILL.md`
- `RELEASE_NOTES.md`
- `tests/test_g4t_end_to_end_acceptance.py` (new)

Read-only context:
- `.devtool/epic/gate4_throughput/gate4_throughput.md`
- `.devtool/epic/gate4_throughput/bdd_scenarios.md`
- `.devtool/epic/gate4_throughput/2026-12-01-gate4-throughput-design.md`
- `.agents/quality/python-quality.json`
- `scripts/verify.sh`

## Design Rationale & Applicable Skills

- Apply `d3nexus:writing-skills` and `d3nexus:doc_quality_check`.
- `SKILL.md` files stay concise; the per-repository material goes to a reference file that
  `SKILL.md` links, which also satisfies `verify.sh` section 8 (every supporting file is referenced).
- The guide states facts recorded in the HLD and the source spec; it prescribes no change this
  kit makes itself (Rule 7).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/quality_check/SKILL.md` (154 lines): execution section and CLI flags.
  - `skills/quality_check/references/gate4-speed-guide.md` (new): how to read Gate 4 timings, then one `##` section per repository.
  - `skills/setup_quality_check/SKILL.md` (102 lines): optional additive manifest keys.
  - `RELEASE_NOTES.md` (35 lines): add an entry at the top of the current notes.
  - `tests/test_g4t_end_to_end_acceptance.py` (new): Tier C1 tests for the three covered scenarios.
- **Downstream Callers**: `scripts/verify.sh` sections 2, 3, 4 and 8 (frontmatter, links, ToC
  anchors, referenced supporting files); `tests/test_ohk2_skill_docs.py`,
  `tests/test_tto_docs_and_slimming.py`, `tests/test_g4t_verify_flags.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: not applicable (documentation and text assertions).

### BDD SCENARIOS

Covers: G4T-HP-12, G4T-EC-12, G4T-AR-08

```gherkin
Scenario: [G4T-HP-12] [Tier C - Integration] The kit manifest runs every suite once per Gate 4
Given ".agents/quality/python-quality.json" of this checkout and "scripts/verify.sh"
When the "epic" profile capability list and commands are read
Then "test" is ["bash", "scripts/verify.sh", "--suites-only", "--full", "--quiet"] and "architecture" is ["bash", "scripts/verify.sh", "--static-only", "--quiet"]
And no other capability of any profile contains the argument "pytest", "unittest" or "scripts/verify.sh"

Scenario: [G4T-EC-12] [Tier C - Integration] The consumer rollout reference names each repository's measured bottleneck
Given "skills/quality_check/references/gate4-speed-guide.md" of this checkout
When its text is read
Then it contains the headings "D3Nexus", "lyrics-sync", "nexus", "android_digital_wallet" and "ios_digital_wallet", the words "closure", "key_commands" and "heavy_capabilities", and a sentence warning that repository-local manifest key whitelists must accept "capability_cache"
And "skills/quality_check/SKILL.md" links to that file

Scenario: [G4T-AR-08] [Tier C - Integration] Documentation and templates describe fail-fast and the cache block
Given "skills/quality_check/SKILL.md", "skills/setup_quality_check/SKILL.md" and "RELEASE_NOTES.md" of this checkout
When their text is read
Then "skills/quality_check/SKILL.md" contains "skipped_after_failure", "--no-fail-fast" and "capability_cache"
And "skills/setup_quality_check/SKILL.md" contains "capability_cache" and "closure", and "RELEASE_NOTES.md" contains "key whitelist"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_end_to_end_acceptance.py::test_g4t_ec_12_speed_guide_names_each_repository` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_end_to_end_acceptance.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ohk2_skill_docs.py tests/test_tto_docs_and_slimming.py tests/test_g4t_verify_flags.py && bash scripts/verify.sh --static-only` | exit 0; contains "PASS — safe to publish" | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py && ruff format --check tests/test_g4t_end_to_end_acceptance.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py tests/test_g4t_end_to_end_acceptance.py --ignore-missing-imports --follow-imports=silent && python3 "$D3NEXUS_KIT/skills/doc_quality_check/resources/scripts/check_document.py" skills/quality_check/SKILL.md skills/setup_quality_check/SKILL.md && python3 "$D3NEXUS_KIT/skills/doc_quality_check/resources/scripts/check_document.py" --require-toc skills/quality_check/references/gate4-speed-guide.md && python3 "$D3NEXUS_KIT/skills/dev-implementation/resources/scripts/check_bdd_traceability.py" plan --scenarios .devtool/epic/gate4_throughput/bdd_scenarios.md --tasks .devtool/epic/gate4_throughput/task_01_restore_green_baseline.md .devtool/epic/gate4_throughput/task_02_fix_loop_granularity.md .devtool/epic/gate4_throughput/task_03_telemetry_guard_and_run_retention.md .devtool/epic/gate4_throughput/task_04_verify_flags_and_kit_manifest.md .devtool/epic/gate4_throughput/task_05_fail_fast_and_web_capability_steps.md .devtool/epic/gate4_throughput/task_06_capability_cache.md .devtool/epic/gate4_throughput/task_07_pre_review_gate_order.md .devtool/epic/gate4_throughput/task_08_docs_registry_and_acceptance.md` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gate4-throughput.xml tests/test_g4t_fix_loop_granularity.py tests/test_g4t_telemetry_guard.py tests/test_g4t_verify_flags.py tests/test_g4t_fail_fast_and_web_steps.py tests/test_g4t_capability_cache.py tests/test_g4t_pre_review_gate.py tests/test_g4t_end_to_end_acceptance.py` | exit 0; results build/test-results/gate4-throughput.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (HLD `Module Contracts and CLI Interfaces`)**: `--no-fail-fast`; skipped checks are
  `BLOCKED` with blocker code `skipped_after_failure`; top-level `capability_cache` with `closure`,
  `artifacts` and `key_commands`; cache-hit checks carry the summary
  `cache_hit: reused PASS from <sha>`; a passing `pr` run writes a `pr` receipt that cannot be
  marked complete; records live under
  `<git common dir>/d3nexus/quality-cache/`; profiles `scheduled` and `release` never read the
  cache; web capabilities are reported as individual steps.
- **Source (HLD `Impact Analysis`, source spec sections 3 and 9)**: measurements and
  recommendations per repository.
- **New contract — `skills/quality_check/SKILL.md`**: add a short subsection, at most 25 lines,
  that names `skipped_after_failure`, `--no-fail-fast`, `capability_cache` and the two profiles that
  bypass the cache, and links `references/gate4-speed-guide.md`; and extend the Gate 4
  Certification step (`L139`) with one sentence stating that a passing `pr` run writes a `pr`
  receipt that `--mark-gate4-complete` refuses. Frontmatter stays `name` plus `description`.
- **New contract — `skills/quality_check/references/gate4-speed-guide.md`**: single H1, a linked table of contents covering every `##`, an
  opening section on declaring `heavy_capabilities`, `capability_cache` (`closure`, `artifacts`,
  `key_commands`) and capability order, the sentence
  "Repository-local manifest key whitelists must accept `capability_cache` before a manifest
  declares it.", and five sections headed exactly `D3Nexus`, `lyrics-sync`, `nexus`,
  `android_digital_wallet` and `ios_digital_wallet` with these recommendations:
  - `D3Nexus`: declare per-capability closures for `acceptance`, `coverage`, `wasm`, `ffi`, web
    `coverage` and `test_e2e` instead of one per-stack closure that includes
    `apps/learning-web/src`; then retire the repository-local cache runner.
  - `lyrics-sync`: half of the recorded `python-core` runs fail, mostly inside `coverage` after
    about three minutes; report test failures and threshold misses with distinct exit codes, declare
    `capability_cache` for `coverage` and `acceptance`, and measure eight test workers against four.
  - `nexus`: declare `capability_cache` for `test` with closure `lib`, `packages`, `test`,
    `pubspec.lock`.
  - `android_digital_wallet`: declare `heavy_capabilities` so the Gradle-backed `format`, `lint`,
    `bcv` and `architecture` capabilities are bounded by the host slot limit together with `test`
    and `coverage`; rely on Gradle's own up-to-date checks rather than `capability_cache` for
    Gradle tasks; recorded telemetry (3 runs) is too thin to rank bottlenecks.
  - `ios_digital_wallet`: declare `heavy_capabilities` including `architecture`
    (`swift test --package-path ArchTests`, the slowest recorded capability) so a failed `format`
    or `lint` stops before it; consider `capability_cache` for `architecture` with closure
    `ArchTests`, `Packages`, `Features`; recorded telemetry (27 runs on one day) is too thin to rank
    bottlenecks.
- **New contract — `skills/setup_quality_check/SKILL.md`**: where optional additive manifest keys
  are described, add `capability_cache` with its `closure` requirement in at most six lines.
- **New contract — `RELEASE_NOTES.md`**: add a `Gate 4 throughput` entry that lists fail-fast, the
  capability cache, the Pre-Review Gate order and the two `verify.sh` flags, and contains the
  phrase `key whitelist` in the sentence about repository-local validators.
- **New contract — tests**: each docstring starts with its bracketed scenario ID; documents are read
  from the repository root resolved from `__file__`.

## Definition of Done

- [ ] `quality_check` and `setup_quality_check` document fail-fast, `--no-fail-fast` and `capability_cache` (V2, V5)
- [ ] The speed guide has the five repository sections, the whitelist warning and is linked from `SKILL.md` (V2, V4, V5)
- [ ] `RELEASE_NOTES.md` carries the Gate 4 throughput entry with the key whitelist warning (V2, V5)
- [ ] The kit manifest runs every suite once per Gate 4 (V2, V5)
- [ ] All 47 scenarios of the epic pass in one run with JUnit XML at `build/test-results/gate4-throughput.xml` (V5)
- [ ] Skill-document suites and the static sections of `verify.sh` pass (V3)
- [ ] `ruff`, `ruff format --check`, `mypy`, `check_document.py` and the BDD plan check pass (V4)
- [ ] Gate 4 `epic` profile wall-clock on the reference host is under 180 s (Gate 5)

## Dependencies & Blockers

- Blocked by [Task 03](../epic/gate4_throughput/task_03_telemetry_guard_and_run_retention.md), [Task 04](../epic/gate4_throughput/task_04_verify_flags_and_kit_manifest.md) and [Task 07](../epic/gate4_throughput/task_07_pre_review_gate_order.md).

## References & Rollback

- Reference HLD: [gate4_throughput.md](../epic/gate4_throughput/gate4_throughput.md)
- Rollback: revert the three documents and `RELEASE_NOTES.md`, delete `skills/quality_check/references/gate4-speed-guide.md` and `tests/test_g4t_end_to_end_acceptance.py`.
