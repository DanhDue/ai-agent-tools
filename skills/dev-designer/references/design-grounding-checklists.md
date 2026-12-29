# Stage 2 Design Grounding & Authoring Checklists

Read when: running `dev-designer` Step 1 (HLD, Check 1, Shared Contracts, BDD), confirming the task breakdown Checkpoint, authoring `task_*.md` contracts in Step 2, or updating/re-grounding an existing epic.

## Table of Contents

- [1. Step 1 Grounding & Pre-Checkpoint Probes](#1-step-1-grounding--pre-checkpoint-probes)
- [2. Step 2 Task Contract & Allowed-Files Checklists](#2-step-2-task-contract--allowed-files-checklists)
- [3. Verification & Threshold Fidelity Rules](#3-verification--threshold-fidelity-rules)
- [4. Re-Grounding & Mid-Epic Updates](#4-re-grounding--mid-epic-updates)

---

## 1. Step 1 Grounding & Pre-Checkpoint Probes

1. **Spec-to-Task Semantic Touchpoint Matrix**: Before confirming the task breakdown, build a compact matrix mapping each approved spec capability to its new/modified crate or module, manifest, migration, composition root, API/OpenAPI route, UI mount, test root, `Allowed files` owner task, and producer-before-consumer `Blocked by` predecessor.
2. **Pinned-Output & Doc-Path Grep Before Checkpoint**: Run the grep for pinned literals, CLI output lines, section lists, JSON keys, golden-replay fixtures, and referencing templates during **Step 1.3 (Check 1)** — record all hits in HLD Impact Analysis *before* BDD authoring, and use Step 2.2 as an `Allowed files` cross-check.
3. **Placeholder-Only Stats for Unwritten Artefacts**: Never invent counts, percentages, or distributions for artefacts written in later steps (e.g. scenario counts before `bdd_scenarios.md` exists). Write explicit placeholders and fill them only by measuring once the target artefact exists.
4. **Satellite Producer Code Grounding**: In Satellite Mode, when the producing epic is `Done` and locally accessible via the `shared-contracts` symlink, add a **Code-Verified Contract Facts** table comparing contract examples against the producer's live handler/DTO code (ID grammar, absent-input defaults, enums, error codes, feature flags) and emit mismatches in an Upstream Contract Handoff Summary.
5. **Runtime, Plugin, DI & Surface Grounding**:
   - **Pinned 3rd-Party Dependencies**: Inspect pinned package source `file:line` for transport, session, formatting, or lifecycle side effects and record citations in `Decisions Already Made`.
   - **Composition-Root Override Test**: Whenever a design replaces or decorates a default DI binding, require at least one real composition-root test (fakes only at process boundaries) verifying registration order and eager-consumer resolution.
   - **Surface Reality & Implicit-Reset Audit**: Verify an active shell navigation path + real data source before placing an entry point on an existing screen; for any plan removing an implicit hard reset (page reload, process restart, cache flush), classify as `migration`/`refactor` and audit every destination for first-entry and repeat-visit behaviour.
   - **Input-Artifact Provenance**: For tasks reading real data or cache directories, record the production writer `file:line` per consumed input artefact and run a real-directory count command before Gate 2 (zero matches = design defect or explicit precondition).
6. **Web UI Pre-Checkpoint & Visual-to-DTO Grounding**:
   - **Read-Only Built-App Probe**: For Web epics whose BDD scenarios assert existing visible UI state (selectors, shortcuts, attributes, HTTP error effects), run one short read-only Playwright probe against the built app before the Checkpoint, quote measured facts beside grounded scenarios, and trace HTTP error branches through the API client wrapper.
   - **Transient-State / No-Flicker Scenarios**: Navigation, transition, or `"keeps state"` UI epics must include a transient-state scenario sampling shared chrome every animation frame (`requestAnimationFrame`) from click to settle under delayed session/data mocks (`~100–200ms`) across every principal auth/UI state.
   - **Prototype-to-Backend-DTO/SQL Field Matrix**: Whenever Stage 1 persisted `assets/*.html` visual mockups, cross-check every dynamic field displayed in the mockup against the live backend DTO struct and SQL/repository query before scoping the epic frontend-only.
7. **Exact File Sets**: When the epic adds or removes a file, search all tests for one that compares the whole content of that folder (a sorted listing, a file count, a snapshot of names). Include suites that a marker or a tag leaves out by default. List each hit in `## Impact Analysis` and in the `Allowed files` of the task that changes the folder.
8. **Old Values of a Changed Rule**: When the epic changes a status code or an access rule, search all tests for the route together with the *old* value. List each hit as a pre-existing test that changes (`(amend)`), not only the tests of the module.
9. **Checkpoint Disclosures**: At the task-breakdown Checkpoint, explicitly surface (a) any `[SE-NN]` Spec Erratum that changes an approved acceptance criterion, and (b) any post-confirmation scenario edits before Gate 2.
10. **Commands in HLD and Task Files**: Run each command that a person or a worker will copy from these files, as [Commands in the Document](../../dev-brainstorming/references/grounding-and-self-review.md#4-hardened-spec-self-review-checklist) says.

## 2. Step 2 Task Contract & Allowed-Files Checklists

1. **Canonical Authoring & Post-Write Concurrent Scan**: Author canonical tasks in `.devtool/epic/<epic_name>/task_<n>_<name>.md` and mirror them via `sync_task_status.py render <epic_name>`; **never** use `.devtool/features/task_*.md` globs when copying or staging. Re-run the concurrent-epic scan immediately *after* writing task files and surface any mid-write collision to Role 1.0.
2. **Complete Consumer & Static-Rule Blast Radius**:
   - Check interface growth (including test doubles created by earlier epic tasks), unconditional DI lookups, and un-gated test directories (`integration_test/`, `# tier: C2`) when editing shared types or screens.
   - **Native Config Build-Wiring**: When modifying iOS entitlements (`CODE_SIGN_ENTITLEMENTS` in `project.pbxproj`/`*.xcconfig`), `Info.plist`, or Android flavor manifests/`manifestPlaceholders` (`build.gradle(.kts)`), prove build consumption, include wiring files in `Allowed files` (or declare external portal preconditions), and enumerate flavors explicitly.
   - **Serialized-Copy Enumeration**: Any task decision removing, redacting, or pruning an entity from an output artefact must include a `Copies of <entity> in the output` list (found by grepping writer + schema/model) with an explicit action per path.
   - **Prior-Epic Pending RFC Tests**: Before Gate 2, grep `test/**` for every RFC/GAP ID scheduled for `ack` and add matching prior-epic tests as exact-path `(amend)` bullets in the final `ack` task's `Allowed files`.
   - **Flutter Virtualized Lists**: When interleaving rows or growing item height in `ListView`/`SliverList`, grep widget/integration suites for `find.byType(<TileType>)` count assertions and include affected suites in `Allowed files` + `REGRESSION`.
   - **Mounted UI Style Entry**: Whenever a task mounts a UI component on a screen, include that screen's stylesheet/style entry file in `Allowed files` and require a real-browser assertion on every mounted screen.
   - **Static Security Rules**: Compare mandated algorithms/constructs (e.g. hash functions, UUID versions) against `.agents/quality/*-quality.json` blocking static/security rules during Step 1.3 and include cheap static security gates in production tasks' `TIER-B` rows.
3. **Grounded `Decisions Already Made`**:
   - Every `Source:` sentence claiming behaviour (`returns`, `excludes`, `refuses`, `selects`) must cite the function body line range (`path:L<start>-L<end>`) or quote a 1-line read-only probe.
   - Any task introducing a new CLI subcommand must enumerate all script admission checks (dirty tree, base ref, round limits) and their covering scenarios.
4. **Scope of a Check**: A row that builds, lints or tests the whole workspace can pass only when no later task holds a file it needs. Otherwise narrow the row to this task's files, or move it to the last task that touches them. No script decides this: which files a compiler needs cannot be read from the task text.

## 3. Verification & Threshold Fidelity Rules

1. **Integration Results & JUnit Provenance**: `Integration results:` in the HLD must cover every task's `TIER-C` test file (or enclosing root directory) and is finalized in Step 2 once task filenames settle. Tier C test filenames/targets must carry a valid integration provenance token (`integration` / `e2e`) recognized by `result_reports.py`.
2. **Tier C Threshold Fidelity & Rollout Task Ownership**:
   - Never fake or stub a component whose output is directly judged by a Tier C threshold assertion — run the real component or a recorded real artefact (otherwise classify as Tier A/B + a live acceptance task).
   - Every HLD `Rollout Strategy` step requiring verification on a reference artefact must be owned by an explicit gated task with a `Verification`/`MEASURE` row before Gate 5 (never left as unowned prose).
   - Cross-stage artefact consumers must include at least one test fixture produced by real producer code or recorded real output; fail-open exception fallbacks must stamp a visible degraded-state field and carry a `Verification` row exercising the fallback.
3. **Comparison Experiments**: Before a run that compares variants, state in the task that (a) each probe item can fail for the weaker variant, (b) no row shows the answer to another row, (c) all variants receive the same knowledge except for the one under test, and (d) the noise between two equal runs is measured first.
4. **Isolation, DI-Gated UI & Strictness Parity**:
   - **No-Model / No-Network Invariants**: Name loader seams in `## Verification Environment` and require a harness/conftest guard raising a non-`Exception` (`BaseException`) error — empty caches or offline env flags do not prove zero loads when `except Exception` fallbacks exist.
   - **DI / Feature-Gated UI**: Any UI built behind a DI/feature gate opened by a later task must be mounted *open* under host-page stress cases (large text scale, narrow width, insets) in the building task, with both tasks' `REGRESSION` rows running the host-page suites.
   - **Harness-Env `REGRESSION` Rows**: When code branches on a harness-only environment variable, include a `REGRESSION` row running with that variable set.
   - **Gate 4 Analyzer Strictness & CWD Invariance**: Per-task analyzer rows must match Gate 4 strictness (e.g. `fvm dart analyze --fatal-infos`); monorepo source-inspection tests must resolve paths CWD-invariantly across root and package runners.
   - **Platform Specifics**: In Kotlin/JVM backticked JUnit method names, use bare scenario IDs (``fun `EPIC-HP-02 - ...`()``) because JVM classfiles forbid `[` and `]`. Tasks owning `.agents/contract_sync.json` or `.agents/contract_map.json` run `sync_contracts.py check` in-task and defer `diff-check` to post-commit `pr`/`epic` gates.
   - **DoD `(Gate 5)` Exemption**: Checkboxes marked `(Gate 5)` stay unchecked (`- [ ]`) through Stage 3, are exempted from the Stage 3 done gate, and are surfaced by `audit_epic.py` at Phase 4.1 Gate 5 sign-off.
   - **Real-Cache Non-CI Smoke Rows**: For data/harvester pipelines, include a non-CI dry-run smoke row against real local cache directories (plus a 4-point manual smoke checklist preamble: port check, fresh-worktree bootstrap, target server, external-write warnings).
   - **CHANGELOG Release-Rename Resilience (`#2586`)**: Acceptance tests reading `CHANGELOG.md` must locate the epic entry by required tokens/markers (e.g. via `tests/_changelog_helper.py`) so they pass both under `## Unreleased` and after release rename to `## X.Y.Z`.
5. **`MEASURE` Batches, Stochastic Gates & Wire Tests**:
   - For stochastic `MEASURE` gates, include an A/A baseline noise run before locking numeric delta thresholds; Tier C wire tests must exercise real protocol adapters and verify parent router body-size limits (e.g. `DefaultBodyLimit`) on large payloads.
   - Keep `MEASURE` batches atomic (never read an unwritten/untracked `Evidence files:` path inside `MEASURE`), tag post-processed outputs as `<path> (derived)` (verified after `GREEN`/`verify`), and note that measurement-only tasks with passing `MEASURE` + non-empty `Evidence files:` pass without a code patch.

## 4. Re-Grounding & Mid-Epic Updates

1. **Re-Grounding a Packaged, Unstarted Epic (`package_epic.py --reground`)**: When a packaged epic with `0` started tasks (`in-progress`/`review`/`done`) has drifted behind base branch commits:
   - Rewrite `backlog` task files in place keeping existing task IDs (append new numbers only for genuinely new scope) and recompute `order:`.
   - Re-run Check 1 (`check_code_impact.py` + `resolve-quality`), `check_epic_readiness.py`, Gate 2 confirmation, and a fresh Principal Review.
   - Re-anchor `handoff.md` and task mirrors via `python3 skills/dev-implementation/resources/scripts/package_epic.py <epic_name> --reground --reason "<summary>"`.
2. **Mid-Epic Additions & Revisions**:
   - Any task added mid-epic must add one-directional `Blocked by` edges for every open task sharing an `Allowed file` and pass `check_epic_readiness.py --post-design`.
   - Any revision promoting an existing check to a pass condition must report its current `<base_branch>` result first or express the gate as "no worse than base" via `record_failure_baseline.py` + `compare_failure_sets.py` with an explicit owner.
   - Record fix-dependent root causes in `## Spec Errata` (`[SE-NN]`) only *after* the verifying run passes (otherwise phrase as an unconfirmed condition to verify).
   - Separate authoritative base-branch task/path state, committed `base..epic/<slug>` diff, and uncommitted worktree state (labelled unmerged/stale) whenever reporting epic status.
