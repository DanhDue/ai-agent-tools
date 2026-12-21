# Principal Review: readiness_packaging_and_contract_parser_hardening

## Round 1

- **Date**: 2026-12-21T15:20:43Z
- **SHA**: 6a60732c8e40641e93e2db7aeb2ffe5d24c38e2f
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Skipped**: agy: deferred (shares excluded family 'google')
- **Kind**: principal
- **Position**: concerns
- **Strongest-Objection**: Two prescribed changes break pinned regressions, and the CLI and recovery contracts admit incorrect behavior.
- **Raw log**: `build/reviews/readiness_packaging_and_contract_parser_hardening_principal_round1_6a60732.raw.log`

### Red-Team Top-3 Risks

1. Parent-path validation becomes ineffective, while tracked-link enforcement breaks an out-of-scope fixture.
2. CLI validation accepts unusable commands and recommends the wrong nextest failure code.
3. Baseline execution and packaging failure paths lose existing safety guarantees.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | [task_01_parser_builtin_and_kit_cli_flags.md:123](./.devtool/epic/readiness_packaging_and_contract_parser_hardening/task_01_parser_builtin_and_kit_cli_flags.md#decisions-already-made), Decisions Already Made | Adding every same-task new path to `planned_dirs_pool` lets each file satisfy its own ancestor check. The read-only probe changed `deep/er/est/x.py` from rejection to acceptance, breaking the assertion at `skills/dev-implementation/resources/scripts/test_check_task_contract.py:234`. Proposed: exclude the current claim as its own witness, require independently declared directory ownership, and preserve the existing negative regression. | fixed in 15bfc9e7 |
| 2 | Important | [task_01_parser_builtin_and_kit_cli_flags.md:125](./.devtool/epic/readiness_packaging_and_contract_parser_hardening/task_01_parser_builtin_and_kit_cli_flags.md#decisions-already-made), Decisions Already Made | A script-wide option union ignores subparser ownership and automatic options. Probes showed it accepts `check_bdd_traceability.py tests ... --tasks task.md`, which argparse rejects, while omitting valid automatic `--help`. Parser registrations are separate at `skills/dev-implementation/resources/scripts/check_bdd_traceability.py:254` and `:262`. Proposed: model the selected parser hierarchy, inherited options, automatic help, and argument boundaries; add positive and negative fixtures. | fixed in 15bfc9e7 |
| 3 | Important | [task_01_parser_builtin_and_kit_cli_flags.md:118](./.devtool/epic/readiness_packaging_and_contract_parser_hardening/task_01_parser_builtin_and_kit_cli_flags.md#decisions-already-made), Decisions Already Made | The proposed `--roots` OR `--results` rule accepts a command the actual CLI rejects: `tests --scenarios bdd.md --results results.xml` exits 2 because `--roots` remains required at `skills/dev-implementation/resources/scripts/check_bdd_traceability.py:264`. That CLI is outside Allowed files. Proposed: add its parser, results-only execution behavior, and affected tests to Task 01’s scope so the approved contract is implemented end to end. | fixed in 15bfc9e7 |
| 4 | Important | [task_02_packaging_gate1_and_dispatch_env.md:117](./.devtool/epic/readiness_packaging_and_contract_parser_hardening/task_02_packaging_gate1_and_dispatch_env.md#decisions-already-made), Decisions Already Made | Raising after writing `handoff.md` leaves the invalid package on disk; a normal retry then encounters the existing-handoff rejection at `skills/dev-implementation/resources/scripts/package_epic.py:520`. Writes occur at `:620`, `:640`, and `:682`; RPCPH-FR-05 asserts only an exception. Proposed: define restoration of prior HLD/handoff contents on validation failure, defer success-state updates, and require failure-injection assertions proving recovery and retry. | fixed in 15bfc9e7 |
| 5 | Important | [task_02_packaging_gate1_and_dispatch_env.md:120](./.devtool/epic/readiness_packaging_and_contract_parser_hardening/task_02_packaging_gate1_and_dispatch_env.md#decisions-already-made), Decisions Already Made | The filler consumer operates on text whose punctuation was deleted at `scripts/resume_context.py:2125`. Probes turn `okay,continue` into `okaycontinue` and `ok;go ahead` into `okgo ahead`, escaping the proposed filler vocabulary. Proposed: normalize punctuation into token separators before consuming words/bigrams, and verify these inputs cannot write Gate 1 while explicit approvals still pass. | fixed in 15bfc9e7 |
| 6 | Important | [task_03_design_gates_manifests_and_rust_grammar.md:121](./.devtool/epic/readiness_packaging_and_contract_parser_hardening/task_03_design_gates_manifests_and_rust_grammar.md#decisions-already-made), Decisions Already Made | The shared recommendation assigns nextest the wrong RED contract. Nextest returns **100** for test failures and **101** for build failures, as defined by its [official exit-code constants](https://nexte.st/rustdoc/src/nextest_metadata/exit_codes.rs). Existing caller coverage uses nextest at `tests/test_v142_task_contract_and_dispatch.py:463`. Proposed: distinguish cargo-test and nextest diagnostics and expected outputs, with separate failing-test and compilation-failure fixtures. | fixed in 15bfc9e7 |
| 7 | Important | [task_03_design_gates_manifests_and_rust_grammar.md:120](./.devtool/epic/readiness_packaging_and_contract_parser_hardening/task_03_design_gates_manifests_and_rust_grammar.md#decisions-already-made), Decisions Already Made | Requiring the package name as a path segment rejects valid layouts; the prescribed predicate rejects package `cart` under `crates/cart-core/tests/api_flow.rs`. It also lacks the LCD-2 custom-target handling. Existing source distinguishes package identity from directory at `skills/dev-implementation/resources/scripts/check_task_contract.py:2652`. Proposed: resolve package names and test targets from manifests, including explicit `[[test]]` paths, and verify renamed directories and duplicate stems across packages. | fixed in 15bfc9e7 |
| 8 | Important | [task_04_readiness_links_baseline_and_traceability.md:116](./.devtool/epic/readiness_packaging_and_contract_parser_hardening/task_04_readiness_links_baseline_and_traceability.md#decisions-already-made), Decisions Already Made / Allowed files | Tracked-link enforcement breaks the required readiness regression suite, which is read-only in this task. Its fixture explicitly leaves epic files uncommitted (`skills/dev-implementation/resources/scripts/test_check_epic_readiness.py:37`) while linking task documents at `:189` and `:315`. Probes confirmed those links fail the new tracked-index predicate. Proposed: authorize fixture amendments that stage its English link targets, preserving separate untracked-link rejection coverage. | fixed in 15bfc9e7 |
| 9 | Important | [task_04_readiness_links_baseline_and_traceability.md:120](./.devtool/epic/readiness_packaging_and_contract_parser_hardening/task_04_readiness_links_baseline_and_traceability.md#decisions-already-made), Decisions Already Made | The permitted `subprocess.run(..., shell=True)` alternative bypasses the existing runner’s heavy-slot coordination, Bash `pipefail`, and process-group timeout cleanup at `skills/dev-implementation/resources/scripts/run_task_checks.py:583`. The probe changed `false \| true` from exit 1 to exit 0. The alternative `rtc.run_command(..., env=...)` is unsupported by its signature at `:569`. Proposed: scope a compatible runner API extension, retain its execution safeguards and command-specific isolation, and verify timeout and pipeline behavior. | fixed in 15bfc9e7 |
| 10 | Important | [task_03_design_gates_manifests_and_rust_grammar.md:78](./.devtool/epic/readiness_packaging_and_contract_parser_hardening/task_03_design_gates_manifests_and_rust_grammar.md#bdd-scenarios), BDD SCENARIOS / RPCPH-EC-03 | Parallel lockfile collision detection appears only in the scenario title. Its Given omits a pair sharing a lockfile, and its Then never asserts a collision warning; V2 can pass without implementing this required behavior. Proposed: add an independent-task fixture sharing one tracked root lockfile and assert the warning, plus an ancestor-dependent negative case. | fixed in 15bfc9e7 |

Raw output:

```text
Position: concerns
Strongest-Objection: Two prescribed changes break pinned regressions, and the CLI and recovery contracts admit incorrect behavior.
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-21T15:26:05Z
- **SHA**: 3ca63cd58f0be3cbbb3097e2b0a2c3b6e2c53e6d
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Skipped**: agy: deferred (shares excluded family 'google')
- **Kind**: principal
- **Scope**: delta from round 1 (6a60732)
- **Position**: concerns
- **Strongest-Objection**: Task 01’s revised directory-witness rule still permits circular grounding.
- **Raw log**: `build/reviews/readiness_packaging_and_contract_parser_hardening_principal_round2_3ca63cd.raw.log`

### Red-Team Top-3 Risks

1. Ungrounded sibling claims can validate each other, while an explicitly declared directory still fails to validate its nested file.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/readiness_packaging_and_contract_parser_hardening/task_01_parser_builtin_and_kit_cli_flags.md:123 (Decisions Already Made) | [INCOMPLETE_FIX] Applying the specified per-entry pool to the existing predicate at skills/dev-implementation/resources/scripts/check_task_contract.py:500 accepts `deep/er/est/a` and `deep/er/est/b` through mutual witnessing. The same read-only probe rejects the promised `packages/new_pkg` plus `packages/new_pkg/lib/src/core.py` case: adding the directory to the pool does not establish descendant coverage. Proposed: retain self-exclusion, require witnesses to resolve acyclically to existing or ancestor-owned directories, explicitly recognize descendants of validated directory claims, and add both cases to V2. | fixed in 27c2862a |

Raw output:

```text
Position: concerns
Strongest-Objection: Task 01’s revised directory-witness rule still permits circular grounding.
Verdict: CHANGES REQUIRED
```

## Round 3

- **Date**: 2026-12-21T15:36:29Z
- **SHA**: 5bc3c6b7f928932afc19ffd8c8fd2c5411aef510
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Family**: openai
- **Skipped**: agy: deferred (shares excluded family 'google')
- **Kind**: principal
- **Scope**: convergence from round 2 (3ca63cd)
- **Position**: approve
- **Strongest-Objection**: none
- **Raw log**: `build/reviews/readiness_packaging_and_contract_parser_hardening_principal_round3_5bc3c6b.raw.log`

### Red-Team Top-3 Risks

1. none

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|

Raw output:

```text
Position: approve
Strongest-Objection: none
Verdict: PASS
```
