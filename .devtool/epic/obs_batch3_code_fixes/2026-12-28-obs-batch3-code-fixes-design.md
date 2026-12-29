# Batch 3 Observations: Targeted Code Fixes Design Spec

- **Epic**: `obs_batch3_code_fixes`
- **Date**: 2026-12-28
- **Base commit**: `68e12014` (local `main`, post Batch 2 merge)
- **PIC**: role-2.1-architect (host profile identifier omitted per session privacy rules)
- **Status**: Approved — Gate 1 passed 2026-12-29

## Table of Contents

- [Premises Checked Against the Repository](#premises-checked-against-the-repository)
- [Architecture and Grouping](#architecture-and-grouping)
- [Detailed Design](#detailed-design)
- [Concurrency, Grounding and Pinned Tests](#concurrency-grounding-and-pinned-tests)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Non-Goals](#non-goals)
- [Shipped Announcement](#shipped-announcement)
- [Observations Addressed](#observations-addressed)
- [Verification Strategy](#verification-strategy)

## Premises Checked Against the Repository

Every Batch 3 item (15 Batch 3 observations plus 3 partial code handoffs from Batch 2) was read verbatim including Status notes and verified against `main` (`68e12014`):

| ID | Repository Shows | Design Consequence |
|---|---|---|
| `2613` | `291423fd` masked profile folder names only inside `evals/claim-evidence-rules/run_scenarios.py`; `skills/dev-implementation/resources/scripts/run_task_checks.py:672` stores unmasked `output_tail`; `scripts/check_exposure.py:201-202` prints `WARN E3 644 tracked files name a host profile directory` and exits `0` because the host profile folder shares the author identifier present across 644 existing tracked files. | Mask host profile folder names before persisting `output_tail` (and shared reply/log sinks), extract/reuse one shared masking helper, and make `check_exposure.py` fail (`exit 1`) when staged or diff-scoped (`--base`) added/modified lines introduce new E3 hits while keeping unchanged pre-existing baseline files as `WARN E3`. |
| `2624` | `skills/dev-implementation/resources/scripts/run_external_review.py:7270` returns `None` when `len(diff.splitlines()) > diff_limit`, dropping Round 1 findings/decisions and omitting `Scope:` from the review record. | Keep Round 1 findings/decisions and render the git diff CLI command when diff exceeds `diff_limit`; emit a warning, record `Scope: full (diff over the limit)` in the metadata, and document in `principal-review/SKILL.md` and `cross-model-review/SKILL.md` that a Round 2 without `Scope: delta` does not confirm a repair. |
| `2632` | `skills/quality_check/resources/scripts/verify_polyglot_registry.py:197-209` (`REBIND_ALLOWED_METADATA_PATTERNS`) omits `review_observation_dispositions.jsonl`. | Add `.devtool/epic/<slug>/review_observation_dispositions.jsonl` to `REBIND_ALLOWED_METADATA_PATTERNS` and its runtime matcher. |
| `2625` | `run_external_review.py:2937-2941` (`_collect_required_task_needs`) collects `Needs` from all non-C2 rows including `MEASURE` rows never executed during pre-checks. | Skip rows with `row.phase == "MEASURE"` (and require `Needs` only for rows/commands pre-checks actually invoke). |
| `2626` | `scripts/persona_config.py:1717-1727` (`classify_dispatch_failure`) ignores `stdout` (`_ = stdout`) and classifies all matches into `"model_unavailable"` or `"task_failure"`. `claude -p` emits OAuth session expiry on `stdout` or `stderr`. | Search both `stdout` and `stderr`, return distinct `"auth_expired"` status with login command hint in `reason` on authentication failures, and document in `dev-implementation`/`dev-config` that `auth_expired` stops via checkpoint/pending-decision without in-session subagent substitution. |
| `2592` | `scripts/reviewer_sandbox.py:172-240` (`clean_environment`/`sandboxed`) strips `SSH_AUTH_SOCK` and secret endings but forwards `NODE_OPTIONS` (`--require`/`--import`), causing sandboxed Node CLIs (`claude`, `kiro`) to fail with `EPERM`; `run_external_review.py:4576-4581` reports only `exit code <N> without valid verdict`. | Strip `--require` / `--import` preload flags from `NODE_OPTIONS` in the sandboxed reviewer environment (while pre-checks keep caller `NODE_OPTIONS`) and include trailing stderr lines alongside failed reviewer exit status. |
| `2539` | Status note (`e7613282`) confirms `sync_task_status.py render` was fixed; `run_external_review.py:7920-7927` still exits `2` on dirty shared checkouts without naming the linked-worktree recovery path, and `principal-review/SKILL.md` / `dev-lifecycle/SKILL.md` lack shared-checkout guidance. | Add clear linked-worktree guidance (`--root` / clean linked worktree at `HEAD`) in `run_external_review.py` dirty refusal output and brief instructions in `principal-review` / `dev-lifecycle`. |
| `2607` | `skills/dev-brainstorming/scripts/helper.js` `window.brainstorm.choice(value)` sends `{type: 'choice', value}`; `skills/dev-brainstorming/scripts/server.cjs:234` checks `if (event.choice)`. | Send `{type: 'choice', choice: value, value}` (and accept `event.choice ?? event.value` for `{type: 'choice'}` in `server.cjs`) with an end-to-end Node/pytest verification reaching the `events` file. |
| `2609` | `skills/dev-implementation/resources/scripts/check_task_contract.py:595` passes `ancestor_new_files or set()` instead of `(prereq_files or set()) \| (ancestor_new_files or set())` to `_grounded_new_claims`. | Pass `(prereq_files or set()) \| (ancestor_new_files or set())` to `_grounded_new_claims` and add regression coverage. |
| `2553` | `scripts/back_pressure.py:136-147` (`has_landed`) inspects only HLD `Status: Done`, leaving spec+plan epics without HLDs counted forever by `awaiting_epics`. | Treat an epic as landed in `back_pressure.py` when `has_landed` finds an active Gate 5 `"Merge ... locally"` (or landed) row later than its last active Gate 4 row, retaining HLD `Status: Done` as the second signal and printing `(no HLD, no Gate 5 row)` next to unlanded entries lacking both. |
| `2622` | `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:2199` calls `contextlib.redirect_stdout(buf)` on the main thread while pool slot threads run concurrently. | Refactor `_invoke_quota_gate` to call `persona_config.evaluate_quota(...)` directly (returning a structured value) or invoke `dev_config.py quota-check --json` in a subprocess without global process `redirect_stdout`. |
| `2611` | Multiple kit scripts (`audit_epic.py`, `run_task_checks.py`, `prove_epic_tests.py`, `sync_task_status.py`, `check_bdd_traceability.py`, `verify_polyglot_registry.py`, `evals/...`) insert temp worktree script folders onto `sys.path` permanently at import/call time; joining multi-suite verification rows in one pytest process leaks stale modules across files. | Scope transient `sys.path` insertions cleanly via a shared context helper (and avoid polluting `sys.path` with foreign worktree copies on import/helper calls), plus add the multi-suite base-verification rule to `dev-designer` verification grammar reference. |
| `2586` | 8 integration tests in `tests/test_*_integration.py` duplicate ad-hoc `## Unreleased` vs version heading checks for `CHANGELOG.md`. | Extract one shared helper in `tests/` (or shared test support module) finding the `CHANGELOG.md` entry naming an epic regardless of `Unreleased` vs released version heading, migrate callers, and add the rename-resilience item to the `dev-designer` checklist. |
| `2559` | No `ruff.toml`, `.ruff.toml`, or `pyproject.toml` exists at repo root; `uv run ruff --version` is `0.17.1` (`line-width = 88`, rules `E4, E7, E9, F`). | Add tracked root `ruff.toml` pinning `line-length = 88` and the active lint rules verified via `ruff check --show-settings`, record ruff version in gate/quality output if applicable, and warn in `setup_quality_check` when a Python project runs ruff without config. |
| `2546` | Status note (`e7613282`) confirms brief instructions already exist; `scripts/persona_config.py:1637-1651` does not disable Claude auto-memory on headless worker dispatch (`claude --help` supports `--settings <file-or-json>` with `autoMemoryEnabled`). | Configure `persona_config.build_dispatch_argv` (for headless `claude` workers) to pass `--settings '{"autoMemoryEnabled": false}'` (or merge cleanly with user `--settings` / `CLAUDE_CODE_DISABLE_AUTO_MEMORY` if applicable) so auto-memory writes are disabled structurally. |
| `2544` | Partial handoff from Batch 2 (`worker-execution-rules.md` docs landed in `68e12014`). `task_contract.py` Condition 5, `run_task_checks.py red`, `resume_context.py` `fix-planner` brief, and `lifecycle_runner.py` / `resume_context.py` JSON parsing remain open. | Implement **both** Condition 5 ancestor acceptance (`red.head` ancestor of `verify.head` when intervening commits touch no task `Allowed files` and `RED` rows are unchanged) and `run_task_checks.py red --hold-back <path>...`; add standing regression questions to `fix-planner` brief in `resume_context.py`; enable `json.loads(..., strict=False)` in runner/extractor JSON parsers. |
| `2617` | Partial handoff from Batch 2 (`SKILL.md` links & `test_tto_docs_and_slimming.py:240` fixed in `68e12014`; probe shows 0 broken cross-file `path.md#anchor` links remain). `scripts/verify.sh` `sec_3` still checks file existence without verifying `#anchor`. | Extend `scripts/verify.sh` `sec_3` to validate `#anchor` fragments on all checked relative Markdown links against target file headings. |
| `2631` | Partial handoff from Batch 2 (`worker-execution-rules.md` docs landed in `68e12014`). `manage_worker_pool.py sweep-observations --list` still prints notes without showing out-of-task fix commits above the list. | Print commits outside tasks (subject + short SHA against `--base`/merge-base) above the unswept list in `manage_worker_pool.py sweep-observations --list`. |

## Architecture and Grouping

All 18 fixes stay local to existing kit modules, CLI entrypoints, verification scripts, and tests — introducing no new daemon processes, databases, or external dependencies. Work decomposes into three clean feature streams matching execution risk and user priority:

```mermaid
flowchart LR
    P["Stream 1: Priority Security & Review State (2613, 2624, 2632)"] --> D["Stream 2: Dispatch, Sandbox & Review Runner (2625, 2626, 2592, 2539, 2546)"]
    D --> L["Stream 3: Lifecycle, Contracts, Quality & Tests (2607, 2609, 2553, 2622, 2611, 2586, 2559, 2544, 2617, 2631)"]
```

- **Cross-family reviewer posture**: Current `dev_config.py status` binds HLD design (`agy/neon`) and programmer (`agy/helium`) both to the `google` family. Stage 2 `/principal-review` and Stage 3 `/cross-model-review` must therefore run on a non-`google` cross-family provider (`codex` recommended; `claude`/`kiro` subject to quota/throttle).

## Detailed Design

### Stream 1: Priority Items (`2613`, `2624`, `2632`)

1. **`2613` — Mask stored profile folder names & diff-scoped E3 enforcement:**
   - Extract or reuse a canonical host-profile masking function (matching `clean_text` in `evals/claim-evidence-rules/run_scenarios.py` and `scripts/check_exposure.py:profile_pattern()`), replacing any host profile folder name under `REAL_HOME/antigravity_homes/` with `<profile>`.
   - Apply masking to `run_task_checks.py` `output_tail` (preserving `output_sha256` on the unmasked byte stream so hash checks stay faithful to exit/command output, or documenting raw digest semantics cleanly while keeping `output_tail` redacted) and any shared reply/log writers in `agy_dispatch.py` / `run_task_checks.py`.
   - In `scripts/check_exposure.py`, keep unchanged tracked files reporting `WARN E3 <count> tracked files name a host profile directory` (exit `0` when no other findings exist, avoiding breakage on 644 existing historical files). Add `--base <ref>` / `--staged` / changed-line inspection so whenever staged or branch diff lines add a new E3 match (lines starting with `+` excluding `+++`), `check_exposure.py` emits a file:line `E3` finding and exits `1`. Keep default CLI invocations backwards-compatible (`test_aeh_check_exposure_integration.py`).

2. **`2624` — Preserve Round 1 findings/decisions above `--diff-limit`:**
   - Refactor `_precompute_delta_inputs` / `delta_round_context` in `run_external_review.py` (`~L7173-7335`) so when `diff` exists and `len(diff.splitlines()) > diff_limit`, the Round 1 findings table, decisions, and `Fixed-Locations` / `Shared-Context` ledgers are **still retained**, the inline diff block is replaced with an explicit notice (`diff omitted: <N> lines > --diff-limit <L>`) plus the runnable `git diff prev_sha..sha -- ...` command, a warning prints to `stderr`, and the written round metadata records `- **Scope**: full (diff over the limit)`.
   - Add one concise sentence to `skills/principal-review/SKILL.md` and `skills/cross-model-review/SKILL.md` noting that a Round 2 record without `Scope: delta` does not confirm repair of prior findings.

3. **`2632` — Allow `review_observation_dispositions.jsonl` in receipt rebind:**
   - Add `".devtool/epic/<slug>/review_observation_dispositions.jsonl"` to `REBIND_ALLOWED_METADATA_PATTERNS` in `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (`~L197-209`) and update the matching helper/regex that checks `changed_metadata_files` during `--rebind-if-code-unchanged` and `--finalize-pre-review`.

### Stream 2: Dispatch, Sandbox & Review Runner (`2625`, `2626`, `2592`, `2539`, `2546`)

4. **`2625` — Exclude `MEASURE` rows from `_collect_required_task_needs`:**
   - In `run_external_review.py:2937-2941`, skip `row.phase == "MEASURE"` when collecting `required_task_needs` so review pre-checks only require env vars for verification commands that pre-checks actually execute (existing `C2` and live-exclusive exclusions stay intact).

5. **`2626` — Classify `auth_expired` cleanly & document no-subagent-fallback rule:**
   - Update `scripts/persona_config.py:classify_dispatch_failure(exit_code, stdout, stderr)` (and `scripts/agy_dispatch.py` status mapping) to inspect **both** `stdout` and `stderr` (and worker JSON/stream event messages when present) using dedicated auth/OAuth-expiry patterns (`oauth session expired`, `failed to authenticate`, `need_login`, `please log in`, refresh failures).
   - Map auth expiration to distinct status `"auth_expired"` (non-zero exit `1`) with an actionable CLI login command hint in `reason` (for example `claude auth login` or provider equivalent), separate from `"task_failure"` and quota errors.
   - Update `skills/dev-implementation/SKILL.md` (via brief concise edit within the 4470-word cap, pushing extended table details to `references/worker-execution-rules.md`) and `skills/dev-config/SKILL.md` to document `auth_expired` alongside the strict prohibition against substituting an in-session subagent: Orchestrator must checkpoint `model_unavailable`, record `--pending-decision`, and stop for Role 1.0.

6. **`2592` — Strip Node preload options in sandboxed reviewer env & show stderr tail:**
   - In `scripts/reviewer_sandbox.py:clean_environment` (or `sandboxed`), strip `--require`, `-r`, `--import`, and `--loader` entries from `NODE_OPTIONS` for sandboxed reviewer processes (`claude`, `kiro`, etc.), preserving any safe flags while leaving caller/pre-check `NODE_OPTIONS` untouched. If stripped values become empty, omit `NODE_OPTIONS` from the child environment.
   - In `run_external_review.py` when a reviewer fails without a valid verdict (`AttemptClassification("bad_review", ...)`), print the last non-empty stderr tail lines (redacted via secret/profile scrubbers) directly below the failure error message so causes like `EPERM` or `ACP initialize failed` appear immediately without hunting raw logs.

7. **`2539` — Actionable linked-worktree guidance on shared dirty checkout:**
   - Update `run_external_review.py:7920-7927` dirty-checkout refusal message to keep existing phrasing (`commit or stash your changes before a review:`) and append actionable next steps for shared checkouts: run the review from a clean linked worktree at `HEAD` (or pass cleanly committed branch copy), keeping existing test substring assertions (`tests/test_erif_runner_isolation_and_preflight_integration.py:1660`) green.
   - Add one short subsection/note in `skills/principal-review/SKILL.md` (and a brief cross-reference in `skills/dev-lifecycle/SKILL.md` within the 2500-word cap) describing the clean temporary linked worktree procedure at `HEAD` followed by fast-forward back to base when another session holds dirty files in the main checkout.

8. **`2546` — Disable Claude auto-memory structurally in headless worker dispatch:**
   - Update `scripts/persona_config.py:build_dispatch_argv` (and/or `agy_dispatch.py` child environment) so headless `claude` dispatches explicitly pass `--settings '{"autoMemoryEnabled": false}'` (merged cleanly if `headless_flags` already supplies `--settings <json|path>`, never breaking user CLI overrides or existing `headless_flags` tests) and/or `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` in child env.

### Stream 3: Lifecycle, Contracts, Quality & Tests (`2607`, `2609`, `2553`, `2622`, `2611`, `2586`, `2559`, `2544`, `2617`, `2631`)

9. **`2607` — Visual companion `window.brainstorm.choice()` payload & server acceptance:**
   - Update `skills/dev-brainstorming/scripts/helper.js` `window.brainstorm.choice(value)` to emit `{ type: 'choice', choice: value, value }` and update `skills/dev-brainstorming/scripts/server.cjs:234` to persist events when `event.choice !== undefined || (event.type === 'choice' && event.value !== undefined)` (normalizing `choice` if missing). Add an automated test verifying `choice()` writes a JSON line to the `events` file.

10. **`2609` — Ground `(new)` paths against `prereq_files`:**
    - Update `skills/dev-implementation/resources/scripts/check_task_contract.py:595` to pass `(prereq_files or set()) | (ancestor_new_files or set())` into `_grounded_new_claims(check, entries, ...)` when `--design` checks a task under `Depends on epic:`, with unit/integration regression tests.

11. **`2553` — `back_pressure.py` Gate 5 fallback when HLD is absent:**
    - Update `scripts/back_pressure.py` (`has_landed` and `awaiting_epics`) so an epic counts as landed if the gate ledger holds an active Gate 5 row (`"Merge ... locally"`, or landed approval) timestamped after its last active Gate 4 row, while preserving HLD `Status: Done` as the secondary check. Expose reason text `(no HLD, no Gate 5 row)` when unlanded epics lack both, matching `back_pressure.py` output contracts cleanly.

12. **`2622` — Remove process-wide `redirect_stdout` from `lifecycle_runner.py` quota gate:**
    - Replace `contextlib.redirect_stdout(buf)` inside `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:2199` (`_invoke_quota_gate`) with structured return values or an isolated `subprocess.run` invocation of `dev_config.py quota-check --json`, preventing worker-thread stdout lines from colliding with quota JSON parsing.

13. **`2611` — Clean `sys.path` isolation for kit loaders & multi-suite verification rule:**
    - Audit and update module-import/worktree loader scripts (`scripts/_worktree_storage.py` or a small shared helper plus callers such as `evals/claim-evidence-rules/run_scenarios.py`, `audit_epic.py`, `run_task_checks.py`, `prove_epic_tests.py`, `sync_task_status.py`) so loading helper modules from another directory temporarily scopes or restores `sys.path` without leaving stale worktree paths behind across separate test files in one pytest process.
    - Add a concise checklist rule under `skills/dev-designer/references/verification-row-grammar.md` stating that multi-suite `REGRESSION` rows must be run once on base before freezing (or split into one row per suite).

14. **`2586` — Shared `CHANGELOG.md` entry lookup helper across acceptance tests:**
    - Extract a single shared helper in a test support module under `tests/` (for example `tests/_changelog_helper.py` or `tests/helpers/changelog.py` imported by test modules — keeping `verify.sh` / ruff / mypy clean) that locates the `CHANGELOG.md` entry containing an epic's tokens/heading regardless of whether the heading is `## Unreleased` or a released `## <version>`. Migrate the 8 duplicated `Unreleased` tests and add a design-checklist reminder in `skills/dev-designer/references/design-grounding-checklists.md`.

15. **`2559` — Deterministic kit-root `ruff.toml` & `setup_quality_check` warning:**
    - Add tracked `ruff.toml` at repo root pinning `line-length = 88`, `target-version = "py311"`, and the exact lint rule set currently enforced (`select = ["E4", "E7", "E9", "F"]`), verified with `ruff check --show-settings` in clean/isolated `HOME` environments and `ruff check` + `ruff format --check` across `.agents/quality/python-quality.json`.
    - Update `skills/setup_quality_check/resources/scripts/scaffold_quality_manifest.py` (and one concise note in `skills/setup_quality_check/SKILL.md`) to warn when scaffolding Python quality config with `ruff` in a repository that has no `ruff.toml`, `.ruff.toml`, or `[tool.ruff]` in `pyproject.toml`.

16. **`2544` (Code Remainder) — Ancestor Condition 5, `red --hold-back`, `fix-planner` brief, `strict=False` JSON:**
    - In `skills/dev-implementation/resources/scripts/task_contract.py` (`evaluate_done_gate` Condition 5): allow `red.head` when it is an ancestor of `verify.head`, all commits between `red.head` and `verify.head` touch **none** of the task's `Allowed files`, and `RED` rows are unchanged.
    - In `skills/dev-implementation/resources/scripts/run_task_checks.py`: add `--hold-back <path>...` to `red` subcommand (validates clean or staged hold-back targets, stashes/backs up dirty hold-back content outside repo diff, restores `HEAD` copies to record `RED`, restores backed-up edits, and compares SHA-256 digests).
    - In `scripts/resume_context.py`: append the two standing regression root-cause questions (`"Is the root cause in product code, the test double, or both? Why didn't earlier tasks' Verification rows catch it?"` + `"A revert passing only names a trigger, not the cause"`) to the `fix-planner` brief; in `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (`L623-L636`), pass `strict=False` to `json.loads` when parsing fenced subagent JSON summary blocks.

17. **`2617` (Code Remainder) — Verify cross-file `path.md#anchor` in `scripts/verify.sh`:**
    - Extend `sec_3` in `scripts/verify.sh` (`~L190-197`) so every relative Markdown link with `#fragment` (`path.md#anchor`) verifies both that the target file exists **and** that `#fragment` matches a Markdown heading anchor in that target file (`0` currently broken links verified on `68e12014`). Keep `sec_4` same-file anchor checks intact.

18. **`2631` (Code Remainder) — Show out-of-task fix commits in `sweep-observations --list`:**
    - Update `skills/dev-implementation/resources/scripts/manage_worker_pool.py` (`sweep_observations` / CLI `--list`) to inspect commits outside task `Allowed files`/task commits on the current branch relative to base (`--base` optional defaulting to `main`/`develop` merge-base detection) and print a clear `Commits outside tasks:` header (short SHA + subject) above the unswept observations list.

## Concurrency, Grounding and Pinned Tests

1. **Concurrency (`#2622`, `#2544` `--hold-back`):**
   - Replacing `contextlib.redirect_stdout` in `lifecycle_runner.py` with a subprocess call or direct structured return eliminates cross-thread stdout capture races between the main thread's quota check and pool slot worker threads.
   - `run_task_checks.py red --hold-back` restores held-back files in a `try ... finally` block so an interrupted or failing `RED` command never loses uncommitted developer/worker edits.
2. **Pinned Existing Tests & Word/Byte Caps (verified):**
   - `tests/test_aeh_check_exposure_integration.py` (E1/E2/E3 warnings & exit codes on full repo scans) — keep base `check_exposure.py` backwards-compatible; trigger new E3 exit `1` only on diff/staged additions.
   - `tests/test_erif_runner_isolation_and_preflight_integration.py:1660` (`"commit or stash your changes before a review:"` literal) — preserve exact prefix in `#2539`.
   - `skills/dev-implementation/SKILL.md` (`<= 4470` words, `test_erif_e2e_acceptance_integration.py:1260`), `skills/dev-lifecycle/SKILL.md` (`<= 2495/2500` words, `test_rvi_texts_integration.py:200`), `skills/dev-designer/SKILL.md` (`<= 22528` bytes), `rules/CRITICAL_RULES.md` (`8192/8192` bytes — leave untouched!). Place detailed prose in `references/` when editing any tight `SKILL.md` and keep `SKILL.md` changes to short pointer/rule lines within headroom.
   - All Python edits must remain cleanly formatted/linted under kit-root `ruff.toml` (`88` chars, `E4, E7, E9, F`) and `mypy` for registered files.

## Shared Contract Warnings

`shared-contracts/` and `.agents/contract_map.json` are absent in this repository. No upstream/satellite wire contract drift applies.

## Non-Goals

- *(Self-chosen boundary, confirmed against user instructions)* Does NOT rewrite host `~/.zshrc` / `ag_run` or delete pre-existing profile names in the 644 historical tracked files (covered separately by `.devtool/features/task_01_replace_host_profile_names_in_tracked_files.md`).
- *(Self-chosen boundary)* Does NOT touch open backlog observation `2522`, login-waiting observation `2528`, `.vscode/settings.json`, `*.vi.md`, or any out-of-scope observations outside the 18 Batch 3 targets.
- *(Self-chosen boundary)* Does NOT alter `rules/CRITICAL_RULES.md` (already at exact `8192`-byte cap) or raise any size caps in existing skill tests.

## Shipped Announcement

Batch 3 ships targeted reliability and safety fixes across worker dispatch, review pre-checks, lifecycle integration, quality linting, and test isolation, resolving fifteen maintenance items and the three remaining code handoffs from Batch 2. Dispatched workers no longer leak host profile folder names into stored evidence tails, write into shared auto-memory, choke on sandboxed Node preload variables, or misclassify expired CLI logins as generic task failures, while the review runner preserves Round 1 findings when diffs exceed line limits and skips measurement env checks it never runs.

## Observations Addressed

| Observation | Outcome | Still open |
|---|---|---|
| `2613` | `resolved` | — |
| `2624` | `resolved` | — |
| `2632` | `resolved` | — |
| `2625` | `resolved` | — |
| `2626` | `resolved` | — |
| `2592` | `resolved` | — |
| `2539` | `resolved` | — |
| `2607` | `resolved` | — |
| `2609` | `resolved` | — |
| `2553` | `resolved` | — |
| `2622` | `resolved` | — |
| `2611` | `resolved` | — |
| `2586` | `resolved` | — |
| `2559` | `resolved` | — |
| `2546` | `resolved` | — |
| `2544` | `resolved` | — |
| `2617` | `resolved` | — |
| `2631` | `resolved` | — |

## Verification Strategy

1. Each task in Stage 2 uses strict TDD (`RED -> GREEN -> REGRESSION -> TIER-B -> TIER-C`) anchored on reproducible behavioral tests in `tests/`.
2. End-of-epic Gate 4 requires `d3nexus prove-tests` (non-exempt negative proof on runtime code/script rows), `audit_epic.py --require-proof`, `check_bdd_traceability.py tests --results`, cross-family review (`codex` or non-`google` provider), and full `verify_polyglot_registry.py --profile epic` (`VERIFY_SH_WORKERS=3`).
3. After user-approved local merge to `main`, close all 18 observations via `./bin/d3nexus obs-close-epic <epic_dir> --base main` and verify `./bin/d3nexus obs-check`.
