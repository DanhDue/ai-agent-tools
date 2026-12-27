# Verification Rows by Platform

Example rows for a task's `## Verification` table, one set per platform, and the command that
produces the test report a `TIER-C` row names after `results`. The table grammar is in
[`SKILL.md`](../SKILL.md); here are only the platform commands.

## Table of Contents

- [How to Read the Examples](#how-to-read-the-examples)
- [Tier C1 vs. Tier C2 Standard Across All 6 Stacks](#tier-c1-vs-tier-c2-standard-across-all-6-stacks)
- [Python](#python)
  - [Task 1..N-1 (Level 1 — Task-Scoped to `Allowed files` + Module/Downstream `REGRESSION`)](#task-1n-1-level-1--task-scoped-to-allowed-files--moduledownstream-regression)
  - [Task N Final Integration & Governance Task (Level 2 — Blast-Radius Scoped + Fast Mechanical Gates)](#task-n-final-integration--governance-task-level-2--blast-radius-scoped--fast-mechanical-gates)
- [Android](#android)
- [Web](#web)
- [iOS](#ios)
- [Rust](#rust)
- [Flutter](#flutter)

## How to Read the Examples

- `RED` rows run before implementation and must fail for the right reason: at an assertion, not at
  an import. If every symbol the test touches already exists when the task starts, or a stub is
  planned, the Expect names the assertion (`exit 1; contains "AssertionError"`). The runner's keyword
  is enough; do not guess the exact message. Keywords: `AssertionError` (pytest; with `--tb=short` an
  `assert` prints it only when it has a message, and a `pytest.raises` that sees no exception prints
  `DID NOT RAISE` instead), `AssertionError` (Vitest; a snapshot prints `mismatched` instead, and
  `toSatisfy`, `toBeOneOf`, `expect.assertions` and `expect.extend` matchers print only their own
  message), `Expected:` (Flutter), `ERR_ASSERTION` (Node), `test result: FAILED` (Rust). For another
  runner, keep the Expect of the platform's example row. When the current code
  raises instead, the Expect names that exception. `GREEN` rows run the new/modified test file(s)
  after implementation. `REGRESSION` rows run the existing test suite of the entire touched module
  plus all *Downstream Callers* listed in `## Impact Analysis & Blast Radius` (never let a
  `Verification` table run only a newly created unit test file). `TIER-B` rows run static lint,
  format check, and strict type-check across **all** `Allowed files` (both production and test
  files), plus architectural boundary checks (`lint-imports` or stack equivalent) when cross-module
  imports, domain layers, or manifests are touched (enforced for all 6 stacks by
  `TierBContractAdapter` in `_stack_lifecycle_registry.py`). `TIER-C` rows run integration tests
  and name the report with `results <path>`.
- For a new symbol of a compiled language, write a stub that compiles and returns a wrong value before the `RED` run, so that each test fails by its own assertion. Otherwise the row fails, or, when its `Expect` also fits a failed build, it gets `red_kind: "load-failure"`, which is weak evidence.
  A new Python module or function needs the stub too: without it the test fails at the missing
  symbol, which is as weak and gets no mark. Plan no stub only when it needs code generation or FFI.
  Then say in the task that no stub is planned and, for pytest, that the import goes inside the test
  function, and use an Expect that also fits the failed build: `exit non-zero`, or `exit 1` for
  pytest. Keep the assertion in the Expect of a task with literal patches too: `--replay` runs its
  `RED` row before the stub exists. It accepts a missing symbol in pytest, Node and Vitest and a
  failed load or build in Cargo, Dart, Flutter, Swift and Gradle, and prints an `R8 NOTE`. The same
  note names a `RED` row that it does not run, because no literal patch changes a test file, for
  example when the test is a Rust unit test in the source file. Replay knows only literal patches,
  so a task that patches a fixture patches its test too. When the product itself is a file in a
  test folder, such as a test helper, write `RED: n/a`: Gate 4 keeps that file and cannot prove the
  test.
- At Gate 4 every `RED` command runs again, twice, in a proof worktree: at HEAD, where it must exit 0
  once the task is implemented, and with the epic's production change removed, where it must not
  pass ([Negative-Test Proof](../../dev-implementation/references/gate4-semantic-integrity.md#negative-test-proof)).
  Name the test that proves the change, by exact node ID or filter. A `RED` row with a `Needs` value
  is never re-run and a `RED: n/a` task is exempt; both are disclosed. A `RED` command that exits 126
  or 127 could not run and fails the row.
- Run `d3nexus resolve-quality --files <planned_files>` when `.agents/quality/*-quality.json`
  manifests exist to derive canonical/forbidden test roots, dual Web V8 LCOV + Tier C2 rules,
  `coverage_floors.json` ratchets, referencing `?v=` templates, and `$D3NEXUS_KIT/skills`-interpolated
  scoped `TIER-B` commands (never emit literal `{skills_dir}` or `{base_ref}` placeholders).
- Replace the paths, package names and flags with the project's own. The rows show the shape, not
  the project's commands; use the commands the HLD's Integration Test Plan already names. For
  dual-floor workspace and diff coverage gates, invoke
  `"$D3NEXUS_KIT/skills/quality_check/resources/scripts/check_diff_coverage.py"`.
- The `results` path must be ignored by git (for example `build/` in `.gitignore`), because the
  report is rewritten on every run and is never committed.
- A report that records a test passing is what proves a scenario identifier. The test name, tag or
  description carries the identifier, and the framework writes it into the report. For every
  `[Tier C - Integration]` scenario, `check_task_contract.py --design` statically derives the
  expected runner classname/path (Python dotted module, Dart file path, Rust `cargo nextest`
  `--test <stem>`) and validates it through `result_reports.is_valid_integration_provenance`
  (paths/stems must carry an integration directory or integration token).
- **Atomic `MEASURE`, `(derived)` evidence & measurement-only tasks**: Primary `Evidence files:`
  are produced inside `MEASURE` rows and bound to `measure` SHA-256 digests (`check_task_contract.py
  --design` flags any `MEASURE` row reading an evidence path neither written earlier nor tracked at
  `HEAD`). Post-processed artefacts generated during `GREEN`/`verify` take the `(derived)` marker
  (e.g., `- \`.devtool/epic/<epic>/evidence/summary.md\` (derived)`) and are bound to `verify`
  digests. `RED: n/a` measurement-only tasks pass the done gate and `audit_epic.py` without a code
  patch when at least one `MEASURE` row passes and declared `Evidence files:` are non-empty.

The first group that fits the task gives its `RED` tactic:

| Task group | `RED` tactic |
|---|---|
| C. Migration, contract or gate wiring, with a change of behaviour | One `RED` row without `Needs` where possible (parsing, mapping, SQL text), then as B or A |
| B. New symbol with new behaviour | Stub, or a planned exception |
| A. Logic or bug fix on an existing API | The Expect names the assertion; no stub |
| D. Refactor or documentation, no new behaviour | `RED: n/a` with a reason; the existing suite passes before and after |

## Tier C1 vs. Tier C2 Standard Across All 6 Stacks

`TierCTaxonomy` (`_stack_lifecycle_registry.py`) separates fast host integration from heavy E2E:

- **Tier C1 (Mandatory `< 5s` host/VM subcutaneous integration)**: Runs on every task without a
  simulator, emulator, device, or live browser (`Needs: —`). Uses real DI, wire fixtures, and
  in-memory persistence.
- **Tier C2 (`Needs:`-gated heavy E2E)**: Launches a simulator, emulator, device, or Playwright
  browser. Command cells MUST end with `# tier: C2` and declare a recognized device/runtime `Needs`
  token (`FLUTTER_DEVICE`, `ANDROID_DEVICE`, `ANDROID_EMULATOR`, `IOS_SIMULATOR`,
  `PLAYWRIGHT_BROWSER`, `DOCKER_LIVE`, `RUST_LIVE_ENV`, or the stack's `default_needs_hint`)
  documented in HLD `## Verification Environment`. `TierCTaxonomy` inspects `RED`, `GREEN`,
  `REGRESSION`, and `TIER-C` rows: non-device env vars never exempt a device-bound Tier C2 command,
  and a device-bound `RED` row lacking a recognized device/runtime token fails design validation.

| Stack | Tier C1 Canonical Target (`< 5s`, `Needs: —`) | Tier C2 Heavy Runtime (`# tier: C2` + `Needs:`) |
| :--- | :--- | :--- |
| **Python** | `tests/integration/` (`pytest -q --tb=short --maxfail=3 --junitxml=...`) | `tests/e2e/` (`Needs: DOCKER_LIVE`) |
| **Android** | JVM / Robolectric `*FlowTest` (`./gradlew :app:testDebugUnitTest --tests '*FlowTest'`) | `./gradlew :app:connectedDebugAndroidTest` (`Needs: ANDROID_EMULATOR`) |
| **Web** | Vitest / Node wire tests (`npx --no-install vitest run tests/integration/...`) | `npx --no-install playwright test tests/e2e/...` (`Needs: PLAYWRIGHT_BROWSER`) |
| **iOS** | `swift test --filter *FlowTests --xunit-output ...` | `xcodebuild test ...` (`Needs: IOS_SIMULATOR`) |
| **Rust** | `cargo nextest run -p <crate> --test '*' --profile ci` | Live/external E2E harness (`Needs: RUST_LIVE_ENV`) |
| **Flutter** | `test/integration/*_integration_test.dart` (`fvm flutter test --file-reporter json:...`) | `integration_test/*_test.dart` (`Needs: FLUTTER_DEVICE`) |

## Python

### Task 1..N-1 (Level 1 — Task-Scoped to `Allowed files` + Module/Downstream `REGRESSION`)

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `uv run pytest -q --tb=short --maxfail=3 tests/unit/test_taxonomy_guard.py::test_parse_node` | exit 1; contains "AssertionError" | — |
| V2 | GREEN | `uv run pytest -q --tb=short --maxfail=3 tests/unit/test_taxonomy_guard.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `uv run pytest -q --tb=short --maxfail=3 tests/unit/test_taxonomy.py tests/unit/test_downstream_caller.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `uv run ruff check src/pkg/taxonomy.py tests/unit/test_taxonomy_guard.py tests/unit/test_taxonomy.py && uv run ruff format --check src/pkg/taxonomy.py tests/unit/test_taxonomy_guard.py tests/unit/test_taxonomy.py && uv run mypy --strict src/pkg/taxonomy.py tests/unit/test_taxonomy_guard.py tests/unit/test_taxonomy.py && uv run lint-imports` | exit 0 | — |
| V5 | TIER-C | `uv run pytest -q --tb=short --maxfail=3 tests/integration/test_taxonomy_bdd.py --junitxml=build/test-results/task_1.xml` | exit 0; results build/test-results/task_1.xml | — |

### Task N Final Integration & Governance Task (Level 2 — Blast-Radius Scoped + Fast Mechanical Gates)

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `uv run pytest -q --tb=short --maxfail=3 tests/integration/test_taxonomy_flow.py::test_full_pipeline` | exit 1; contains "AssertionError" | — |
| V2 | GREEN | `uv run pytest -q --tb=short --maxfail=3 tests/integration/test_taxonomy_flow.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `uv run pytest -q --tb=short --maxfail=3 tests/unit/test_taxonomy.py tests/unit/test_downstream_caller.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `uv run ruff check src/pkg/taxonomy.py tests/integration/test_taxonomy_flow.py && uv run ruff format --check src/pkg/taxonomy.py tests/integration/test_taxonomy_flow.py && uv run mypy --strict src/pkg/taxonomy.py tests/integration/test_taxonomy_flow.py && uv run lint-imports && python3 "$D3NEXUS_KIT/skills/dev-implementation/resources/scripts/check_bdd_traceability.py" plan --scenarios .devtool/epic/<epic_dir>/bdd_scenarios.md --tasks .devtool/epic/<epic_dir>/task_*.md` | exit 0 | — |
| V5 | TIER-C | `uv run pytest -q --tb=short --maxfail=3 tests/integration/test_taxonomy_flow.py --junitxml=build/test-results/task_n.xml` | exit 0; results build/test-results/task_n.xml | — |
| V6 | TIER-C | `uv run pytest -q --tb=short --maxfail=3 tests/e2e/test_taxonomy_live.py --junitxml=build/test-results/task_n_e2e.xml # tier: C2` | exit 0; results build/test-results/task_n_e2e.xml | DOCKER_LIVE |

Report: `pytest --junitxml=<path>`.

> **Chained vs. split `TIER-B` rows:** `check_task_contract.py` splits unconditional sequential shell chains (`&&` and `;`) when matching registered `lint` and `type_check` capabilities (tails after `||` or `|` are excluded). Both a single chained `V4 | TIER-B` row and separate `V4`/`V5` `TIER-B` rows are valid.

> **`check_bdd_traceability.py` flags:** `plan` requires both `--scenarios <bdd_scenarios.md>` and `--tasks <task_*.md ...>`, and `tests` requires both `--scenarios <bdd_scenarios.md>` and `--roots <test_dir ...>`, for example `python3 "$D3NEXUS_KIT/skills/dev-implementation/resources/scripts/check_bdd_traceability.py" tests --scenarios .devtool/epic/<epic_dir>/bdd_scenarios.md --roots tests/integration`; `check_task_contract.py --design` fails a row that omits either flag.

## Android

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `./gradlew :feature:cart:testDebugUnitTest --tests '*CartDiscountGuardTest'` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `./gradlew :feature:cart:testDebugUnitTest --tests '*CartDiscountGuardTest'` | exit 0; contains "BUILD SUCCESSFUL" | — |
| V3 | REGRESSION | `./gradlew :feature:cart:testDebugUnitTest --tests '*CartViewModelTest' :feature:checkout:testDebugUnitTest` | exit 0; contains "BUILD SUCCESSFUL" | — |
| V4 | TIER-B | `./gradlew spotlessCheck detekt :konsist-test:test apiCheck` | exit 0; contains "BUILD SUCCESSFUL" | — |
| V5 | TIER-C | `./gradlew :app:testDebugUnitTest --tests '*CartFlowTest'` | exit 0; results app/build/test-results/testDebugUnitTest | — |
| V6 | TIER-C | `./gradlew :app:connectedDebugAndroidTest # tier: C2` | exit 0; results app/build/outputs/androidTest-results/connected | ANDROID_EMULATOR |

Report: Gradle writes JUnit XML under `build/test-results/<task>/`. Name that directory after
`results`; every `.xml` file inside it is read. In Kotlin/JUnit test names, use bare identifiers or
`@DisplayName`/`@Tag` for BDD scenario IDs (never put `[...]` brackets in Kotlin function names).
`V5` is **Tier C1** (JVM/Robolectric `*FlowTest`); `V6` is opt-in **Tier C2** (`# tier: C2` +
`Needs: ANDROID_EMULATOR`).

## Web

When `.agents/quality/*-quality.json` exists, run `d3nexus resolve-quality --files <planned_files>` to adopt its `$D3NEXUS_KIT/skills`-interpolated `type_check`/`lint` commands, V8 LCOV unit-test rules, and `?v=` template requirements instead of inventing ad-hoc `npx` calls. Never use bare `npx <bin>` (it can hang on interactive install prompts in headless subagents) — always pass `npx --no-install <bin>` (or explicit `npx --yes --package <pkg> <bin>` when a non-interactive install is intentionally required).

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `npx --no-install vitest run src/cart/discount-guard.test.ts` | exit 1; contains "AssertionError" | — |
| V2 | GREEN | `npx --no-install vitest run src/cart/discount-guard.test.ts` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `npx --no-install vitest run src/cart/store.test.ts src/checkout/summary.test.ts` | exit 0; contains "passed" | — |
| V4 | TIER-B | `npx --no-install eslint src/cart/store.ts src/cart/discount-guard.test.ts src/cart/store.test.ts && npx --no-install tsc --noEmit` | exit 0 | — |
| V5 | TIER-C | `npx --no-install vitest run tests/integration/cart-wire.test.ts --reporter=junit --outputFile=build/test-results/cart-wire.xml` | exit 0; results build/test-results/cart-wire.xml | — |
| V6 | TIER-C | `env PLAYWRIGHT_JUNIT_OUTPUT_FILE=build/test-results/e2e.xml npx --no-install playwright test tests/e2e/cart.spec.ts --reporter=junit # tier: C2` | exit 0; results build/test-results/e2e.xml | PLAYWRIGHT_BROWSER |

Report: choose the reporter that writes JUnit XML (`V5` is fast **Tier C1** Vitest/Node wire
integration; `V6` is **Tier C2** hermetic Playwright E2E with `# tier: C2` and `Needs:`).

- `node --test --test-reporter=junit --test-reporter-destination=<path>`
- `vitest --reporter=junit --outputFile=<path>`
- `playwright test --reporter=junit`, with the file set by the `PLAYWRIGHT_JUNIT_OUTPUT_FILE`
  environment variable or the `outputFile` option of the reporter in `playwright.config`.

## iOS

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `swift test --package-path Packages/Cart --filter CartDiscountGuardTests` | exit 1; contains "error" | — |
| V2 | GREEN | `swift test --package-path Packages/Cart --filter CartDiscountGuardTests` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `swift test --package-path Packages/Cart --filter CartReducerTests && swift test --package-path Packages/Checkout --filter CheckoutSummaryTests` | exit 0; contains "passed" | — |
| V4 | TIER-B | `swiftformat --lint Packages/Cart/Sources/CartReducer.swift Packages/Cart/Tests/CartDiscountGuardTests.swift Packages/Cart/Tests/CartReducerTests.swift && swiftlint lint --strict --config quality/.swiftlint.yml Packages/Cart/Sources/CartReducer.swift Packages/Cart/Tests/CartDiscountGuardTests.swift Packages/Cart/Tests/CartReducerTests.swift` | exit 0 | — |
| V5 | TIER-C | `swift test --package-path Packages/Cart --filter CartFlowTests --xunit-output build/test-results/cart.xml` | exit 0; results build/test-results/cart.xml | — |
| V6 | TIER-C | `xcodebuild test -scheme App -destination 'platform=iOS Simulator,name=iPhone 16' # tier: C2` | exit 0; results build/test-results/ios-sim.xml | IOS_SIMULATOR |

Report: `swift test --xunit-output <path>` (**Tier C1** host `*FlowTests`). XCTest results go to
the named file. Swift Testing writes its results to a second file beside it, so pass the directory
after `results` when the tests use Swift Testing. Converting an `.xcresult` bundle from **Tier C2**
`xcodebuild test` to JUnit is the project's job: add a script to the repository and run it in the
row's command; this kit does not read `.xcresult`.

## Rust

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `cargo test -p cart --lib discount_guard` | exit 101; contains "test result: FAILED" | — |
| V2 | GREEN | `cargo test -p cart --lib discount_guard` | exit 0; contains "test result: ok" | — |
| V3 | REGRESSION | `cargo test -p cart --lib && cargo test -p checkout --lib` | exit 0; contains "test result: ok" | — |
| V4 | TIER-B | `cargo fmt --check && cargo clippy --all-targets -- -D warnings` | exit 0 | — |
| V5 | TIER-C | `cargo nextest run -p cart --test '*' --profile ci` | exit 0; results target/nextest/ci/junit.xml | — |
| V6 | TIER-C | `cargo nextest run -p cart --test e2e_live --profile ci # tier: C2` | exit 0; results target/nextest/ci/e2e.xml | RUST_LIVE_ENV |

Report: `cargo nextest` (**Tier C1** fast host integration; add `# tier: C2` + `Needs:` for
external/live E2E) with a JUnit section in `.config/nextest.toml`:

```toml
[profile.ci.junit]
path = "junit.xml"
```

nextest writes the file to `target/nextest/<profile>/junit.xml`. Any task editing source files of a
crate/package that has in-source unit tests (`#[cfg(test)]` / `#[test]`) MUST include that
crate/package's whole unit-test target (e.g. `cargo test -p <crate> --lib`) in `REGRESSION` rather
than naming only `--test <integration_bin>` integration binaries.

`cargo test` exits `101` on a test failure, so a Cargo `RED` row never expects `exit 1`; write
`exit 101; contains "test result: FAILED"`, which also tells a failed assertion from a build that
never ran the test. `cargo nextest run` exits `100` on a test failure and `101` on a build failure,
so its `RED` row expects `exit 100; contains "FAIL"`. `check_task_contract.py --design` fails a
`cargo test` or `cargo nextest run` `RED` row that expects `exit 1`.

A `cargo test -p <crate> --test <stem>` or `cargo nextest run -p <crate> --test <stem>` row runs the
integration binary `tests/<stem>.rs` of that crate (or the `path` of its matching `[[test]]` table
in `Cargo.toml`). List the caller under `Downstream Callers` by its repository path
(`crates/<crate>/tests/<stem>.rs`); `check_task_contract.py` resolves `<crate>` through its
manifest, so a renamed crate directory and a sibling crate's identically named test stay distinct,
and without `-p` any `**/tests/<stem>.rs` matches. For `[Tier C - Integration]` tasks, every
`--test <stem>` must satisfy `result_reports.is_valid_integration_provenance` (carry an integration
token), and multi-crate `cargo nextest run -p crate_a -p crate_b` commands should cover each crate's
integration `--test` binary (specifying fewer `--test` stems than `-p` crates emits a warning).

Under `Target Files & Symbols`, `check_epic_readiness.py` R5 requires every identifier code span to
exist in its file unless the word `new` immediately precedes that span. Write `new` before each new
symbol (new `A`, new `B`), because a list written as new `A`, `B` fails on `B`.

Keep a source file's inline tests in one trailing `#[cfg(test)]` module: the proof keeps that module
at HEAD while it reverts the rest of the file. A file with `#[cfg(test)]` or `#[test]` items
elsewhere is reverted whole, its failing rows are `UNPROVABLE`, and the existing-test lock treats
the whole file as test content.

## Flutter

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `fvm flutter test test/cart/cart_discount_guard_test.dart` | exit 1; contains "Expected:" | — |
| V2 | GREEN | `fvm flutter test test/cart/cart_discount_guard_test.dart` | exit 0; contains "All tests passed" | — |
| V3 | REGRESSION | `fvm flutter test test/cart/cart_bloc_test.dart test/checkout/checkout_cubit_test.dart` | exit 0; contains "All tests passed" | — |
| V4 | TIER-B | `fvm dart format --output=none --set-exit-if-changed lib/cart/cart_bloc.dart test/cart/cart_discount_guard_test.dart test/cart/cart_bloc_test.dart && fvm dart analyze --fatal-infos lib/cart/cart_bloc.dart test/cart/cart_discount_guard_test.dart test/cart/cart_bloc_test.dart` | exit 0; contains "No issues found" | — |
| V5 | TIER-C | `fvm flutter test test/integration/cart_integration_test.dart --file-reporter json:build/test-results/cart-c1.json` | exit 0; results build/test-results/cart-c1.json | — |
| V6 | TIER-C | `fvm flutter test integration_test/cart_flow_test.dart --file-reporter json:build/test-results/cart.json # tier: C2` | exit 0; results build/test-results/cart.json | FLUTTER_DEVICE |

Report: `flutter test --file-reporter json:<path>`, which writes the Dart JSON test events that
`results` reads. `V5` is mandatory **Tier C1** host VM integration
(`test/integration/*_integration_test.dart`); `V6` is opt-in **Tier C2** device/emulator E2E
(`integration_test/` with `# tier: C2` + `Needs: FLUTTER_DEVICE`). In `TIER-B`, pass explicit
file-scoped `Allowed files` paths to `fvm dart analyze` rather than whole-package directories
(such as `packages/core/lib`) when gitignored codegen (`*.g.dart`, `*.freezed.dart`) exists under
that directory. In Flutter monorepos,
`REGRESSION` rows run from the repository root should list explicit test subdirectories (e.g.
`fvm flutter test packages/cart/test/bloc`) or resolve paths relative to `Platform.script`/package root
so tests remain CWD-invariant when sibling tests open `File('test/fixtures/...')`. For non-CI
real-cache/device smoke rows, pair `# tier: C2` + `Needs:` with a 4-point manual smoke preamble
(preconditions, exact launch command, observable pass signal, and cleanup/rollback step).
