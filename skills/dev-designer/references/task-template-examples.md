# Development Designer — Task Templates, Platform Matrices & Examples

> Detailed templates and platform command matrices extracted from [dev-designer/SKILL.md](../SKILL.md) to keep the core designer prompt compact.

---

## 1. LachyFS Kanban Task Frontmatter & Structure

```yaml
---
id: "task_<number>_<name>"
status: "todo"          # backlog | todo | in-progress | review | done
priority: "high"        # low | medium | high
assignee: null
epic: "<epic_name>"
dueDate: null
created: "<ISO-8601 timestamp>"
modified: "<ISO-8601 timestamp>"
completedAt: null
labels: ["architecture", "feature"]
order: "a<number>"
review_tier: "full"     # optional: "full" for high-risk/multi-module tasks; omit or "skip" for trivial single-file tasks
---
```

Set `review_tier: "full"` for any task whose `Allowed files` may edit a load-bearing path of `.agents/config/charter.json` (including the charter file itself); readiness rule `R10` fails otherwise ([project-charter.md](../../dev-lifecycle/references/project-charter.md#load-bearing-paths)).

### Canonical Section Layout (`task_<number>_<name>.md`)
1. **Title**: `# Task <number>: <Task Name>`
2. **Epic Reference**: `Epic: [<epic_name>](../epic/<epic_name>/<epic_name>.md)`
3. **Requirement Analysis**: Context, boundaries, and acceptance constraints for this single task.
4. **Files**:
   - `Allowed files:` Exact paths or globs (`*`, `?`, `**`) this task may create `(new)`, edit, or delete (no bare directories; omit `.devtool/` status/mirror/evidence files except explicit protected paths). Whenever a task modifies shared `.css` or `.js` assets, grep every referencing `*.html`, `*.astro`, `*.jinja`, and `*.jinja2` template and add all of them to the same task's `Allowed files` so `?v=` cache-bust updates commit atomically.
   - **`(amend)` for a pre-existing test vs. same-epic `(new)`**: a task may change a test that exists at the merge base only through an exact-path bullet with `(amend)` and a reason after the dash (rules: [verification-row-grammar.md](verification-row-grammar.md#rule-9-the-amend-marker-for-pre-existing-tests)). A test file created `(new)` by a completed predecessor task in the same epic needs only to be listed in `Allowed files` (no `(amend)` required). Worked example, where the first test file is amended and the second is created:
     ```markdown
     Allowed files:
     - `src/session/verify.py`
     - `tests/unit/test_verify.py` (amend) — BDD-AUTH-12 changes the expired-token status from 500 to 401
     - `tests/unit/test_verify_expiry.py` (new)
     ```
   - `Read-only context:` Paths only read, including `(new)` files from upstream tasks.
   - **Surgical `target_files` Anchors**: Under `## Impact Analysis & Blast Radius`, whenever modifying an existing file `> 200` lines, list the exact target symbol plus `(L<start>-L<end>)` line range so Stage 3 implementers use bounded reads.
5. **Design Rationale & Applicable Skills**:
   - Web: Playwright (primary hermetic browser gate), Node.js `--test` / Vitest, Astro check, optional `browser_subagent` (with `DevToolsActivePort` pre-flight + Playwright fallback)
   - Python: `python-quality-check`, `pytest`, `ruff`, `mypy`, `import-linter`
   - Rust: `rust-quality-check`, `xtask`, `wasm-pack`
   - Flutter: `flutter-ui-audit`, Mason bricks, `build_runner`
   - Android: `android-ui-audit`, `android-api-integration`, `moshi_dto_generator`
   - iOS: `ios-ui-audit`, `tuist generate`, `ArchTests`
6. **Impact Analysis & Blast Radius**: Target Files & Symbols (with `(L<start>-L<end>)` for files `> 200` lines), Downstream Callers (`- **Downstream Callers**: \`<caller_module>\`, \`<downstream_test_file>\``), Cross-Platform Bridges (`MethodChannel`), Target Coverage Threshold (`100%` Security, `>= 85%` Domain, `>= 80%` UI).
7. **BDD Scenarios (`### BDD SCENARIOS`)**: `Covers: <ID>, <ID>` directly under heading (omit only on zero-scenario tooling tasks), followed by verbatim `Given / When / Then` blocks copied from `bdd_scenarios.md`. In Kotlin/JUnit test implementations, carry scenario IDs via bare identifiers or `@DisplayName`/`@Tag` rather than `[...]` brackets inside function names.
8. **Verification (`## Verification`)**: See [`verification-rows.md`](verification-rows.md) and [`verification-row-grammar.md`](verification-row-grammar.md).
   - Every task MUST include at least one `REGRESSION` row (or expanded `GREEN`/`TIER-C` command) running the full test suite of the touched module and all *Downstream Callers* listed in `## Impact Analysis & Blast Radius` — never only a newly created unit test file. Any task editing source files of a crate/package that has in-source unit tests (`#[cfg(test)]` / `#[test]`) MUST include that crate/package's whole unit-test target (e.g. `cargo test -p <crate> --lib`) in `REGRESSION` rather than naming only `--test <integration_bin>` binaries.
   - `TIER-B` lint/format (`ruff check`, `ruff format --check` or stack equivalent) and type-check (`mypy --strict` or stack equivalent) MUST target **all** `Allowed files` (both production files and new/modified test files), plus `lint-imports` (or contract boundary check) whenever cross-module imports or contracts are touched.
   ```markdown
   | ID | Phase | Command | Expect | Needs |
   |----|-------|---------|--------|-------|
   | V1 | RED | `uv run pytest -q --tb=short --maxfail=3 tests/unit/align/test_ctc_padding_guard.py::test_reject_short_audio` | exit 1; contains "AssertionError" | — |
   | V2 | GREEN | `uv run pytest -q --tb=short --maxfail=3 tests/unit/align/test_ctc_padding_guard.py` | exit 0; contains "passed" | — |
   | V3 | REGRESSION | `uv run pytest -q --tb=short --maxfail=3 tests/unit/align/test_ctc.py tests/unit/pipeline/test_align_caller.py` | exit 0; contains "passed" | — |
   | V4 | TIER-B | `uv run ruff check src/pkg/align/ctc.py tests/unit/align/test_ctc_padding_guard.py tests/unit/align/test_ctc.py && uv run ruff format --check src/pkg/align/ctc.py tests/unit/align/test_ctc_padding_guard.py tests/unit/align/test_ctc.py && uv run mypy --strict src/pkg/align/ctc.py tests/unit/align/test_ctc_padding_guard.py tests/unit/align/test_ctc.py && uv run lint-imports` | exit 0 | — |
   | V5 | TIER-C | `uv run pytest -q --tb=short --maxfail=3 tests/integration/test_align_bdd.py --junitxml=build/test-results/task_1.xml` | exit 0; results build/test-results/task_1.xml | TEST_DATABASE_URL |
   ```
   Follow with verbatim boilerplate:
   ```markdown
   ## Stop and Report If

   - A command, path, symbol or anchor named in this task does not match the repository.
   - A Verification row fails for a reason other than its Expect.
   - The work needs a change to a file outside Allowed files, or to a protected path.
   - The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or
     Covers line.
   - A variable named in the Needs column is unset.
   ```
   Then `## Decisions Already Made`, `## Definition of Done` (checkboxes `- [ ] <criterion> (V2, V3, V5)` or `(Gate 5)` on every bullet — every non-`(Gate 5)` item must be ticked `- [x]` with a brief mechanical result note such as `exit 0, 42 passed` before `status: "done"` or `completedAt` is set; `(Gate 5)` items remain unchecked through Stage 3 for Phase 4.1 sign-off), `## Dependencies & Blockers` (`Blocked by [Task N](...)`), and `## References & Rollback`:
   ```markdown
   ## Definition of Done

   - [ ] New CTC padding guard unit tests pass (V2)
   - [ ] Touched module and downstream caller regression suites pass without regressions (V3)
   - [ ] Lint, format check, strict type-check across all Allowed files, and import boundary checks pass (V4)
   - [ ] Assigned BDD integration scenarios pass with fresh JUnit XML report (V5)
   ```

---

## 2. `task_01` Shared-Contract Templates

### Unit 0 Contract-First Landing
- Plan shared contracts, public interfaces, and DB migrations as a small **Unit 0** landed first on `develop` before parallel feature branches begin.
- Ban feature-branch contract `Version:` bumps outside Unit 0. When a Unit 0 contract update runs directly on the base branch, pass `--allow-on-base` to `sync_contracts.py ack`; always scope with `--rfc <ID>` (never `--all-rfcs`).

### Case A — Hub Mode (`shared-contracts/` Physical Directory)
- **Title**: `# Task 1: Update Canonical Shared Contracts and Cross-Repo Ledger (<domain>)`
- **Persona**: Contract Owner / System Architect + QA Red Team.
- **Files Allowed**: `shared-contracts/<domain>/api_contract.md`, `shared-contracts/<domain>/architecture_and_flow.md`, `shared-contracts/<domain>/gaps_and_rfcs.md` (`(new)` if first creation), and `.agents/contract_sync.json` (plus `.agents/contract_map.json` when adding waivers).
- **Decisions Already Made**: Exact schema shapes, field types, defaults, Non-Breaking Schema Guarantees, and the `sync_contracts.py ack` watermark update owned by `task_01`.
- **Verification**: `check_document.py`, schema diff audit, Non-Breaking Schema checks, `sync_contracts.py ack` + `sync_contracts.py diff-check` verification (use a `Run:` / `Run after edits:` fenced bash block if replaying command-driven ack updates).
- **Output**: Parallel Handoff Summary listing domain, modified contract paths, `.agents/contract_sync.json` ack state, payload additions/rules, and satellite task prompts.

### Case B — Satellite Mode (`shared-contracts/` Symbolic Link)
- **Title**: `# Task 1: Synchronize Consumer Models, Adapters, and Fixtures with Upstream Contract (<domain>)`
- **Persona**: TDD Master (Tier A) + QA Red Team.
- **Files Allowed**: Satellite-internal DTOs, serializers, clients, fixtures, tests only — **STRICTLY EXCLUDES `shared-contracts/`**.
- **Interactive Cross-Repo Hub Commit Flow (when sharing local filesystem)**:
  1. Write proposed RFC/contract additions through the symlink into Hub's physical files (`gaps_and_rfcs.md`, `api_contract.md`).
  2. Display `git -C $(readlink -f shared-contracts)/.. diff shared-contracts/<domain>/`.
  3. Stop and ask: *"Do you confirm committing this contract change to the Hub repository? (Y/N)"*.
  4. On confirmation: `git -C $(readlink -f shared-contracts)/.. add shared-contracts/<domain>/ && git -C $(readlink -f shared-contracts)/.. commit -m "[CONTRACT] <title>"`.
  5. Record watermark: `python3 skills/sync-shared-contracts/resources/scripts/sync_contracts.py ack --domain <domain> --snapshot <new_snapshot_id>`.

---

## 3. Platform 3-Tier Testing Matrix

| Platform | Tier A (Unit) | Tier B (Governance & Lint) | Tier C (Integration & Acceptance) |
|---|---|---|---|
| **Flutter** | `fvm flutter test` / `melos test` (`bloc_test`, Mocktail) | `check_module_boundaries.sh`, `check_license_header.sh`, `melos format`, `melos analyze` | `integration_test/` host composition root (`AppRoutes`, `AppEventBus`), `./scripts/testWithCoverage.sh` |
| **Android** | `./gradlew testDebugUnitTest` (JUnit, MockK, Turbine) | Konsist K1–K10 (`:konsist-test:test`), BCV (`apiCheck`), Detekt, Spotless | Host `:app` + `:shell`, `./scripts/acceptance_check.sh` |
| **iOS** | `swift test --package-path <Pkg>` | `check_module_boundaries.sh`, `ArchTests`, `swiftlint`, `swiftformat --lint` | `App/` + `Shell/` composition root, `tuist generate --no-open && xcodebuild test` |
| **Web / FE** | `node --test`, Vitest, Jest | `tsc --noEmit`, framework check (`astro check`), `prettier --check`, `eslint` | Hermetic Playwright E2E + screenshots/DOM/CSS assertions (primary); optional interactive `browser_subagent` with `DevToolsActivePort` pre-flight + Playwright fallback |
| **Python** | `uv run pytest -q --tb=short --maxfail=3 tests/unit/` | `ruff check`, `ruff format --check`, `mypy --strict`, `lint-imports` | `tests/integration/` & `tests/e2e/` (`uv run pytest -q --tb=short --maxfail=3`) |
| **Rust** | `cargo test --lib` | `cargo fmt --check`, `cargo clippy -D warnings`, `cargo deny check`, `xtask check-boundaries` | `cargo test --test '*'` / `just acceptance` + `just wasm-test` |

---

## 4. Parallel Execution Architecture & Diagram Rules

```mermaid
flowchart TD
    subgraph SPEC["Specification & Architecture (HLD)"]
        HLD["High-Level Design<br/>(Use Cases, Sequence & Integration Plan)"]
    end

    subgraph PHASE1["Phase 1: QA Red Team (Adversarial Decoupling)"]
        BDD["BDD Scenarios (Gherkin syntax)<br/>⚠️ Strictly Decoupled from Coding"]
        TAG{"Categorization & Contract Freeze"}
    end

    subgraph PARALLEL["Parallel Execution Tracks (dispatching-parallel-agents)"]
        direction LR
        subgraph TIER_A["Tier A: TDD Master (Dev Persona)"]
            UNIT_SCENARIOS["[Tier A - Unit] Scenarios"]
            RED["1. RED: Failing Unit Tests"]
            GREEN["2. GREEN: Minimal Feature Code"]
            REFACTOR["3. REFACTOR: Clean Code & Formatter"]
            VERIFY_A["Web: node --test / vitest<br/>Flutter: melos test<br/>Android: ./gradlew testDebugUnitTest<br/>iOS: swift test<br/>Python: pytest tests/unit<br/>Rust: cargo test --lib"]
        end

        subgraph TIER_C["Tier C: System Integration & E2E Engineer"]
            FLOW_SCENARIOS["[Tier C - Integration] Scenarios"]
            FLOW_TESTS["Host Integration Flow & E2E Tests<br/>(integration_test, *FlowTest.kt, tests/e2e)"]
            SYS_ASSERT["Assert DI, Navigation Stack, Lifecycle,<br/>Auth Gating Replay, Feature Seams"]
            BROWSER_VERIFY["Web: Hermetic Playwright E2E + Screenshots<br/>(optional browser_subagent after DevToolsActivePort pre-flight)"]
            FLOW_TESTS --> SYS_ASSERT --> BROWSER_VERIFY
        end
    end

    subgraph TIER_B["Tier B: Automated Governance Gates"]
        GATE["Web: tsc --noEmit + astro check<br/>Flutter: check_module_boundaries + melos analyze<br/>Android: Konsist K1-K10 + BCV apiCheck + detekt<br/>iOS: check_module_boundaries + ArchTests + swiftlint<br/>Python: ruff + mypy + lint-imports<br/>Rust: clippy -D warnings + xtask check-boundaries"]
    end

    subgraph SYNC["Sync Checkpoint & Acceptance Verification"]
        MERGE["Merge & Sync Checkpoint"]
        VERIFY_C["Web: tests/e2e + browser verification<br/>Flutter: ./scripts/testWithCoverage.sh<br/>Android: ./scripts/acceptance_check.sh<br/>iOS: tuist generate + xcodebuild test<br/>Python: pytest tests/integration<br/>Rust: just acceptance + wasm-test"]
    end

    HLD -->|100% Independent Derivation| BDD
    BDD --> TAG
    TAG -->|Track 1: Disjoint Feature Files| UNIT_SCENARIOS
    TAG -->|Track 2: Disjoint Host Test Files| FLOW_SCENARIOS

    UNIT_SCENARIOS --> RED --> GREEN --> REFACTOR --> VERIFY_A
    REFACTOR -.->|Code Changes Validated by| GATE

    VERIFY_A --> MERGE
    BROWSER_VERIFY --> MERGE
    GATE --> MERGE
    MERGE --> VERIFY_C
```

### Parallel Track Rules (`dispatching-parallel-agents`)
1. **Strict Contract Freeze**: Lock public interface contracts (`AppRoutes`, `AppEventBus`, DTOs, State/Action signatures) before spawning Subagent 1 (Tier A) and Subagent 2 (Tier C).
2. **Disjoint File Sets**: Subagent 1 touches only feature/package sources (`src/{pkg}/**`, `features/**`, `crates/*/src/**`); Subagent 2 touches only host integration testbeds (`tests/e2e/**`, `integration_test/**`, `tests/integration/**`); neither edits root manifests (`package.json`, `pubspec.yaml`, `pyproject.toml`, `Cargo.toml`) concurrently.
3. **ATDD Sync Checkpoint**: Subagent 2's integration flow tests act as ATDD Red tests until both merge at Sync Checkpoint and verify Green.

---

## 5. HLD Document Structure & Diagram Lint Standards

Required sections for `.devtool/epic/<epic_name>/<epic_name>.md` (English-only; a legacy `.en.md` name is accepted):
1. **Table of Contents**: Links every `##` heading.
2. **Meta Data**: Epic name, Status (pre-packaging Stage 2 `- **Status**:` MUST start with a valid lifecycle token — e.g. `Draft (...)`, `Design (...)`, `Proposed (...)`, `Planning (...)`, `Planned (...)`, or `Queued (backlog) — behind <epic>` when queued behind another epic, matching `check_epic_readiness.py` and `check_tasks.py`; never invent free-form prefixes; `package_epic.py` transitions this to `Packaged (YYYY-MM-DD)` -> `In Progress` -> `Done`), `- **PIC**: <profile_account_id>`, `- **Change kind**: feature|migration|refactor`, `- **Design model**: <model id>`, Target Release, Platform, `- **Depends on epic**: <list or none>`, `Source Spec` link (when derived from `dev-brainstorming`), and `Approved Visual Companions` linking `assets/*.html` whenever Stage 1 persisted approved HTML mockups into `.devtool/epic/<epic_name>/assets/`.
3. **Background**: Problem statement and goals.
4. **Goals & Non-Goals**: Scope fence.
5. **Architecture, Feature Map & Technical Design ("Prompt to Maintain")**:
   - 1 `mermaid flowchart TD`/`LR` architecture diagram (never legacy `graph TD`/`LR`).
   - Conditional `mermaid sequenceDiagram` (multi-actor/async/IPC/state-machine epics only).
   - **Feature Maintenance Map**: Canonical Source Paths & Entry Points, Core Invariants & Config Knobs, Extension & Troubleshooting Guide.
   - **Integration Test Plan**: `Integration test roots:`, `Protected paths:`, `Integration results:`, optional `Integration results (live, needs: ...)`, and `## Verification Environment`.
   - **Least-Confident Decisions**: `## Least-Confident Decisions` holds exactly three entries `### LCD-<n>: <title>`, each with `- **Assumption**:`, `- **If wrong**:` and `- **Tasks**:` ([grammar](design-risk-sections.md)).
   - **Behaviour Oracle**: for a `migration` or `refactor`, `## Behaviour Oracle` with `- **Oracle**:`, `- **Oracle tasks**:` and `- **Pinned by**:` ([grammar](design-risk-sections.md)).
6. **Shared & Hot Surfaces (`## Shared & Hot Surfaces`)**: Required section listing every shared contract, hot doc, registry, CLI entrypoint, or migration surface touched by the epic and naming its single owning task so parallel epics and `d3nexus landing-queue advise` see overlap upfront.
7. **Shared Contract Impact**: `None — self-contained feature` or schema/field/protocol rules + compatibility plan.
8. **BDD Suite Reference**: Links `.devtool/epic/<epic_name>/bdd_scenarios.md` (do not inline raw Gherkin in the HLD). Never fabricate counts, line numbers, or benchmark statistics for files not yet authored — use explicit `TBD (measured after Task N)` placeholders until the artefact exists.
9. **Observations Addressed**: `## Observations Addressed`, copied from the spec and kept current. The body is either the line `None.` or one table with the header `| Observation | Outcome | Still open |`, a separator row and one row per task-observer entry, e.g. `| 2505 | resolved | |` and `| 2601 | partial | The check runs for Python tasks only. |`. The outcome is `resolved` or `partial`; `Still open` is required for `partial` and empty for `resolved`. `check_epic_readiness.py` validates the table, `audit_epic.py` prints the `OBSERVATIONS_ADDRESSED:` line, and `d3nexus obs-close-epic <epic_dir> --base <base>` closes the `resolved` entries and notes the `partial` ones after the epic has landed.
10. **Rollout Strategy & Mitigation**: Phased rollout and rollback plan. Assign every gated rollout or validation step to a concrete task or `(Gate 5)` DoD item, and include a 4-point manual smoke preamble (preconditions with the [source of each one](../../dev-brainstorming/references/grounding-and-self-review.md#2-empirical-parser--runtime-grounding-probes), exact launch command, observable pass signal, cleanup/rollback) whenever manual or live-cache validation is required.
11. **Kanban Tasks Breakdown**: Format planned filenames as inline code spans (`` `task_01_<name>.md` ``) in Step 1 before Gate 2 creates task files so `check_document.py` passes, then upgrade them to relative Markdown links (`[Task 01](task_01_<name>.md)`) in Step 2 right after writing task files.
12. **Spec Errata**: Single-line bold `- **[SE-NN] <short title>**: <decision>` entries, each with its section reference and the decision taken (never wrap the bold heading across multiple lines; `package_epic.py --check-only` rejects malformed wrapped headings). Record mid-epic errata *after* implementation verification confirms the amended behavior (not speculatively ahead of verification).

### Diagram & Markdown Lint Rules
- **Mermaid**: Always `flowchart` (never `graph`), quote labels containing `()[]{}::/&`, clean alphanumeric/underscore IDs, no trailing semicolons, close every `subgraph ... end`.
- **Graphviz DOT**: Semantic shapes (`diamond`, `box`, `plaintext`, `ellipse`, `octagon`, `doublecircle`), semicolons after statements, quoted multi-word IDs, `->` in `digraph`, `cluster_` subgraph prefix.
- **Markdown**: Single H1, no skipped heading levels, space after `#`, no trailing punctuation in headings, language tags on all fenced code blocks, no trailing whitespace or hard tabs.
