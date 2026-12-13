# Principal Review: verification_integrity

## Round 1

- **Date**: 2026-12-13T05:54:21Z
- **SHA**: 7ee9344208b65cf383eba0d9333e55245dda0a1c
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Kind**: principal
- **Raw log**: `build/reviews/verification_integrity_principal_round1_7ee9344.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Critical | .devtool/epic/verification_integrity/verification_integrity.md:353, “Gate 4 Binding and Mode Switch” | The fast path bypasses the new proof requirement. Read-only probes confirmed that `lifecycle_runner.py:5721` audits without `--require-proof`, then `verify_polyglot_registry.py:1325` rebinds certification without reading negative proof. A previously certified receipt can therefore bypass enforce mode after upgrade. Proposed: extend Tasks 09, 11 and 12 to validate the proof before both automated and CLI rebind paths; add acceptance coverage for legacy certification with no proof receipt. | fixed in 08b6c12e |
| 2 | Important | .devtool/epic/verification_integrity/task_09_gate4_binding_and_integrity_mode.md:110, “Decisions Already Made” | Updating the schema does not update runtime validation. `skills/quality_check/resources/scripts/validate_quality_contract.py:77` independently lists permitted keys; probes returned BLOCKED for both `enforce` and `report`. That file is outside Allowed files. Proposed: add the validator and its tests to this task, permit the optional key, and validate its enum through the actual quality execution path. | fixed in 08b6c12e |
| 3 | Important | .devtool/epic/verification_integrity/task_02_registry_runner_signals_and_rust_splitter.md:107, “Decisions Already Made” | The advertised `proof_keep_globs` override is absent from all six provider schemas, which reject additional properties; see `skills/rust-quality-check/resources/schemas/rust-quality.schema.json:5`. Proposed: include the six schemas in Allowed files, define the optional string-array property, and verify configured overrides against their schemas. | fixed in 08b6c12e |
| 4 | Important | .devtool/epic/verification_integrity/task_03_amend_grammar_and_existing_test_detector.md:107, “Decisions Already Made” | The detector misses configured test paths and unsplittable inline Rust tests. The existing classifier at `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py:2175` returns false for `checks/case_math.py` and `src/pricing.rs`; step 5 handles only `trailing`. Task 05 likewise omits configured test globs when retaining tests. Proposed: give Tasks 03 and 05 a shared classifier incorporating `test_routing.canonical_test_globs`, and conservatively lock pre-existing unsplittable Rust test content. Add coverage for both omissions. | fixed in 08b6c12e |
| 5 | Important | .devtool/epic/verification_integrity/task_07_prove_epic_tests_classification.md:136, “Decisions Already Made | classification” — A successful control that runs zero tests is accepted. A subsequent revert compilation failure becomes PROVEN despite the selected test never running at HEAD. Proposed: apply `no_tests_ran` to control output before accepting the control; report BLOCKED and add a zero-tests-control/build-failure scenario. | fixed in 08b6c12e |
| 6 | Important | .devtool/epic/verification_integrity/task_08_prove_reuse_faults_and_cli.md:107, “Decisions Already Made | probes” — `RevertOutcome.unsplittable` is never incorporated into classification. When removal of an unsplittable test produces a compilation failure before a no-tests marker, Task 07 reports PROVEN, contradicting the spec’s “never PROVEN” guarantee. Proposed: propagate affected unsplittable tests into UNPROVABLE classification before interpreting exit codes, with coverage for compilation failure after test removal. | fixed in 08b6c12e |
| 7 | Important | .devtool/epic/verification_integrity/task_08_prove_reuse_faults_and_cli.md:105, “Decisions Already Made | reuse” — The reuse predicate accepts BLOCKED receipts. Recovering disk space, restoring a missing command, or rerunning after a transient control failure leaves the matching BLOCKED receipt reusable indefinitely; lifecycle commands do not supply `--no-cache`. Proposed: automatically rerun BLOCKED receipts and test recovery without changing commits or manually removing evidence. | fixed in 08b6c12e |
| 8 | Important | .devtool/epic/verification_integrity/task_01_runner_output_fixtures_and_test_support.md:76, “Verification” | V1 checks fixture assets that remain at HEAD during proof. All fifteen Allowed files are classified as tests, so reverting production leaves this test passing and produces NOT_PROVEN. The HLD’s candidate-tooling self-application route therefore cannot certify this task. Proposed: classify this fixture-only task as RED-exempt, retain its assertions under GREEN, and make the bootstrap tooling route explicit. | fixed in 08b6c12e |
| 9 | Important | .devtool/epic/verification_integrity/task_14_end_to_end_acceptance_and_suite_registration.md:87, “Verification” | V1 has no remaining implementation trigger. Its proof/audit/certification behavior is supplied entirely by completed dependencies; Task 14 adds acceptance tests and suite registration. A correctly written acceptance test already passes, violating the required RED result and triggering Stop-and-Report. Proposed: declare this acceptance-only task RED-exempt, or target a newly introduced registration behavior that demonstrably fails before Task 14. | fixed in 08b6c12e |
| 10 | Important | .devtool/epic/verification_integrity/task_11_runner_report_and_cold_diff_briefs.md:98, “Decisions Already Made | final report” — Only the audit receipt receives a freshness check. Old Gate 4 and proof receipts still print PASS after production changes. Existing certification explicitly checks candidate binding at `skills/quality_check/resources/scripts/verify_polyglot_registry.py:1256`; the proposed report does not. Proposed: validate Gate 4 candidate binding and proof applicability before rendering their statuses, display stale receipts as UNKNOWN, and test an old PASS receipt after a source commit. | fixed in 08b6c12e |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-13T06:12:10Z
- **SHA**: 6354603ef1008a3d0dffddf68fe622e0f44d73d0
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Kind**: principal
- **Scope**: delta from round 1 (7ee9344)
- **Raw log**: `build/reviews/verification_integrity_principal_round2_6354603.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|

Raw output:

```text
Verdict: PASS
```
