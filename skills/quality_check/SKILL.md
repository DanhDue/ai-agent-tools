---
name: quality_check
description: Platform-neutral quality gatekeeper and orchestrator that discovers project-registered providers from .agents/quality/check_quality.json, validates versioned contracts, aggregates verdicts (FAIL > BLOCKED > PASS), and renders immutable SHA-bound executive reports.
---

# Platform-Neutral Quality Check Orchestrator

## Overview

You are the Master Quality Orchestrator and Governance Gatekeeper. Your role is platform-neutral: you do not embed
ecosystem-specific compilers, testing tools, or heuristics. Instead, you act as the composition root for project quality,
discovering registered capability providers via dependency injection, fanning out execution across all selected providers,
validating versioned contracts, and synthesizing a single deterministic Gate 4 verdict bound to an immutable commit SHA.

Execution is strictly read-only: quality certification verifies existing code and never mutates source files or applies
auto-fix scripts during verification.

## Architecture and Execution Sequence

```mermaid
flowchart TD
    CALLER["Caller supplies profile, base ref, and target SHA"] --> NORMALIZE["Step 0: Normalize request and verify repository SHA"]
    NORMALIZE --> REGISTRY["Step 1: Load .agents/quality/check_quality.json"]
    REGISTRY --> VALIDATE["Step 2: Validate registry and select providers"]
    VALIDATE --> FANOUT["Step 3: Fan out invocation across all selected providers"]
    FANOUT --> HEAD_CHECK["Step 4: Verify finished repository HEAD matches initial SHA"]
    HEAD_CHECK --> CONTRACT_CHECK["Step 5: Validate provider results and reconcile plan"]
    CONTRACT_CHECK --> REDUCE["Step 6: Aggregate statuses and render executive report"]
    REDUCE --> VERDICT{"Overall status"}
    VERDICT -->|"PASS"| LGTM["Render Gate 4 LGTM for verified SHA"]
    VERDICT -->|"FAIL"| REJECT_FAIL["Report product defects"]
    VERDICT -->|"BLOCKED"| REJECT_BLOCKED["Report infrastructure blockers"]
```

## Step-by-Step Orchestration Workflow

### Step 0: Input Normalization and Invocation Contract

Normalize caller parameters:
- `profile`: Defaults to `pr` for direct interactive invocations. Formal lifecycle callers (`dev-implementation`, `dev-lifecycle`) must pass explicit profile (`epic`, `scheduled`, `release`).
- `base_ref`: Branch or ref used for blast radius, changed-file scope, and impact analysis (e.g. `main`, `develop`). When `--base-ref` is omitted, `verify_polyglot_registry.py` auto-derives it in priority order: `--base-ref` -> `check_quality.json` `base_ref` -> `.agents/contract_map.json` `base_ref` -> ancestor-aware `refs/remotes/origin/HEAD` (`origin/<branch>` when local `<branch>` is behind, else `<branch>`) -> the single local trunk, or the one of `develop` and `main` that `HEAD` forked from, failing closed with `BLOCKED` (`unresolved_base_ref`) before running any capability when ambiguous or missing.
- `repository_sha`: The 40-character commit SHA to certify. If omitted, resolve immediately using `git rev-parse HEAD`.

Construct the immutable invocation payload:

```json
{
  "contract_version": 1,
  "profile": "<profile>",
  "base_ref": "<base_ref>",
  "repository_sha": "<sha>"
}
```

Validate the invocation using [validate_quality_contract.py](resources/scripts/validate_quality_contract.py). If invocation parameters are invalid, halt immediately with status `BLOCKED`.

**Docs-Only & Scope-Aware Short-Circuit (`scope_unmodified`)**:
- Before fanning out heavy compiler/test providers, inspect `git diff --name-only <base_ref>...HEAD` (plus staged/unstaged modifications).
- If 100% of modified files are prose or documentation (`*.md`, `docs/**`, `.devtool/**`) and zero build-shipping files are touched, route directly to `d3nexus:doc_quality_check` instead of running code providers.
- For individual UI capabilities (`ui_review`, `@flutter-ui-audit`, `@android-ui-audit`, `@ios-ui-audit`), if the diff against `<base_ref>` modifies zero UI/presentation files, the capability short-circuits immediately with `status: "NOT_APPLICABLE"` and `not_applicable_reason: {"code": "scope_unmodified", "detail": "..."}`.

**Pre-Flight Duration Estimation (Zero-LLM)**:
- Before running medium/heavy checks, run the deterministic estimator (`light <60s` skips `schedule()`, `medium 60..240s` -> `180s`, `heavy >240s` -> `240s`, or `300s` with `--has-e2e`):

```bash
python3 scripts/estimate_heartbeat.py --quality-profile "<profile>" --json
```

**Pre-Flight Concurrency Gate (Read First)**:
- Before a heavy gate, look for concurrent heavy processes (`cargo`, `rustc`, Playwright) in a separate read-first call, or behind an `if` guard that exits before launch. Never chain the check beside the gate command with `;`: the gate then launches whatever the check found.
- Quiet-wait recipe; its last line records the base SHA at gate start (compared in Step 3):

```bash
busy() { pgrep -f '[c]argo |[r]ustc|[p]laywright' >/dev/null; }
for _ in $(seq 30); do busy || break; sleep 20; done
if busy; then echo "host busy: gate not launched"; exit 2; fi
git rev-parse "<base_ref>"
```

### Step 1: Project Registry Loading

Load the project quality manifest located at `.agents/quality/check_quality.json` from the repository root:

```bash
python3 skills/quality_check/resources/scripts/validate_quality_contract.py registry .agents/quality/check_quality.json --profile "<profile>"
```

- **Profiles & Additive v1 Contract**: Registries and provider manifests support 4 profiles (`pr`, `epic`, `scheduled`, `release`; `pr` and `epic` required for legacy v1 compatibility). Optional top-level `base_ref` (non-whitespace git ref), `pool_mounts` (`symlink` or `cow_copy`, path-traversal guarded), `test_state_isolation` (`shared` | `slot`), and `host_heavy_concurrency` (`int >= 0`, default `2`, overridable via `D3NEXUS_HEAVY_QUALITY_SLOTS`) configure default diff base, worker-pool mounts, slot test-state locking, and host heavy-capability serialization in `check_quality.json`. Provider manifests support unified capabilities (`anti_stub`, `security`, `security_deps`, `pr_diff_audit`, `workspace_audit`, `pr_impact`, `workspace_impact`, `license`), optional `heavy_capabilities` (explicit heavy-slot capability list overriding `DEFAULT_HEAVY_CAPABILITIES`), `proof_keep_globs` (stack manifest/lockfile globs kept at HEAD during `d3nexus prove-tests`), dual-floor `coverage` (`min_package_coverage`, `exclude_package_floor`, `min_diff_coverage`, `diff_base`, and optional `package_floors` passed via `--package-floors` to `{skills_dir}/quality_check/resources/scripts/check_diff_coverage.py` supporting LCOV, Cobertura XML, and JaCoCo XML, where `--package-floors` ratchets override the global package floor for matched files and expose `enforced_coverage_pct` in `--json` output), `standards_catalog` (`.agents/quality/standards_catalog.json`), `extensions`, `task_tier_b`, `test_routing`, and `triage_surfaces`. The registry's optional `verification_integrity` key is described under [Verification Integrity Switch](#verification-integrity-switch).
- **CLI Output Modes & Provenance**: Payload-producing subcommands (`validate_quality_contract.py registry`, `invocation`, `reconcile`) preserve full JSON output by default and support `--compact` (1-line `PASS:` summary) and `--verbose`. Boolean validation subcommands (`validate_quality_contract.py capability`, `result`), all 6 `validate_<stack>_quality.py` CLIs, and `check_diff_coverage.py` emit a compact 1-line `PASS:` summary by default (opt-in `--verbose` / `--json`). Non-`PASS` contract outputs include installed kit provenance (`[kit=d3nexus@<version>, schema=<path>]`); verify kit version alignment before diagnosing consumer manifest or rollout mismatches.

Fail-closed rules:
- If `.agents/quality/check_quality.json` is missing or unreadable: halt with status `BLOCKED`. Never attempt fallback platform detection.
- If the registry contains unknown fields, unsupported schema versions, duplicate provider IDs, invalid `pool_mounts`, or empty provider lists: halt with status `BLOCKED`.
- If no provider matches the requested profile: return `BLOCKED` with finding `empty_selection`.
- If a selected provider's skill is unresolvable in the active environment: halt with status `BLOCKED`.

### Step 2: Provider Invocation Fan-Out

For every provider selected by the registry for the requested profile:
1. Provide the identical immutable invocation payload, adding the provider's `provider_id` and `required` flag.
2. Invoke the provider skill (e.g. `d3nexus:rust-quality-check`).
3. Providers execute read-only checks matching their declared profile capabilities.
4. Collect one structured result document per provider.

Independent providers may run concurrently. Output ordering is never dependent on execution order.

### Step 3: Stale-Evidence and Final HEAD Verification

Before accepting provider evidence, verify current repository HEAD:

```bash
git rev-parse HEAD
```

If current HEAD differs from `repository_sha`, repository state drifted during execution. All collected evidence is rejected as stale, and the overall run returns `BLOCKED`.

Compare `git rev-parse "<base_ref>"` with the value recorded at gate start (Step 0). Whenever the live base branch moves mid-run (`end_base_sha != start_base_sha`), the runner emits `BASE_MOVED_DURING_RUN:` (listing overlapping branch-modified files, or `no overlap`) (Obs `2538`), always leaves `landing_certified: false`, and requires re-running the gate on the live base (`base moved during run`).

### Step 4: Result Contract Validation and Plan Reconciliation

Reconcile collected provider results against the execution plan (or run the compact polyglot runner with `--execute --compact`, which streams zero-token `[quality_check] <i>/<n> <provider>:<cap> (<elapsed>s elapsed)` ticks to `stderr` every `--heartbeat-interval` seconds [default `15.0`], serializes heavy capabilities across concurrent repositories via `_host_heavy_semaphore.py` [`fcntl.flock` slots `1..K`, `K=2` default via `host_heavy_concurrency` or `D3NEXUS_HEAVY_QUALITY_SLOTS`, lock-directory-scoped `D3NEXUS_HEAVY_SLOT_HELD_DIR` re-entrancy guard for nested child processes, `0ms` lock wait for static checks], updates namespaced `runs[run_id]` inside `.devtool/state/quality_active.json` with signal-safe `SIGINT`/`SIGTERM` child reaping, writes isolated logs under `build/quality/<provider>/runs/<run_id>/<cap>.log`, and emits single-line `GATE_PASS:` summaries or at most 25 trailing lines on failure):

```bash
python3 skills/quality_check/resources/scripts/verify_polyglot_registry.py .agents/quality/check_quality.json --profile "<profile>" --base-ref "<base_ref>" --execute --compact
python3 skills/quality_check/resources/scripts/verify_polyglot_registry.py .agents/quality/check_quality.json --profile "<profile>" --base-ref "<base_ref>" --plan --compact
python3 skills/quality_check/resources/scripts/validate_quality_contract.py reconcile "<plan_json>" --results "<result_files...>"
```

Runner flags and compact diagnostics:
- **`--plan` vs `--execute`**: Omitting `--execute` still runs live providers unless `--plan` or `--results` is supplied. Pass `--plan` for a zero-side-effect dry run previewing ordered `provider:capability` steps, `heavy` flags, and read-only `_capability_cache.peek()` status without spawning commands, writing `gate4_receipt.json`, or touching `.devtool/state/quality_active.json`.
- **Live step events**: each finished step writes one `GATE_STEP: status=<PASS|FAIL|BLOCKED|NOT_APPLICABLE|ABORTED> step=<provider>:<capability> elapsed=<s> run_elapsed=<s> log=<path> run=<id> [reason=<code>]` line at once to `stderr` and `build/quality/gate_events.log`, between two `GATE_RUN:` lines. A running step without log output and CPU use for `--stall-after` seconds (default `300`, `0` = off) is reported as `GATE_STALL:` and not ended. A `FAIL` line names what competed for the host (`beside=`, `load=`, `short=`); `GATE_WARN:` reports short memory or disk at the start ([guide](references/gate4-speed-guide.md#how-heavy-steps-share-the-host)). `--watch [--watch-from <offset>]` follows that file and returns at the first problem or at the end of the run ([Watching a Gate Run](../dev-lifecycle/references/orchestration-roles.md#watching-a-gate-run)). Verdicts, receipts, exit codes and `stdout` do not change.
- **`--no-cache`**: Bypasses capability cache reads to force live execution while refreshing cache records on clean `PASS`.
- **`--host-memory-gate {0,2,4}` & `--host-load-max <float>`**: Apply to the outer runner only; inherited `D3NEXUS_HOST_MEMORY_GATE`, `D3NEXUS_HOST_LOAD_MAX`, and `D3NEXUS_HOST_LOAD_WAIT` are scrubbed from child capability environments.
- **Compact hints**: Cached passes append `(cache_hit: <short_sha>)`; zero-line diff checks emit `GATE_NOT_APPLICABLE:` (never cached as `PASS`); failures emit `BRANCH_HISTORY_HINT:` (branch-modified failing paths in `<base_ref>...HEAD`) or `FAILURE_ATTRIBUTION_RULE:`, plus `KIT_PROVENANCE_HINT:` when output references installed-kit bindings.

Validation guarantees:
- Every result document matches [provider-result.schema.json](resources/schemas/provider-result.schema.json).
- Identity fields (`provider_id`, `profile`, `repository_sha`, `started_head`, `finished_head`) match the invocation.
- Missing results or duplicate results for a provider generate synthetic `BLOCKED` findings.
- Evidence references resolve cleanly to recorded evidence artifacts.

### Fail-Fast and Capability Cache

- **Order**: fast static capabilities declared after the first heavy one run just before it; every other capability keeps its declared place ([Capability order](references/gate4-speed-guide.md#reading-timings-and-declaring-speed-ups)).
- **Fail-fast**: in profiles `pr` and `epic`, once a capability of a provider has failed, the next heavy capability and every later one are recorded `BLOCKED` with blocker code `skipped_after_failure`, naming the first failed capability; the provider verdict stays `FAIL`. Pass `--no-fail-fast` to `verify_polyglot_registry.py` to run them all. Profiles `scheduled` and `release` always run everything. The web provider follows the same rule and reports each web capability as its own step.
- **`heavy_gate_turn.lock` & `10.0 GiB` / `20.0 GiB` disk floor**: Every `epic`/`release` gate run acquires the machine-wide `heavy_gate_turn.lock` under `$REAL_HOME/.d3nexus/locks/` (stripping `antigravity_homes/<profile>`, recording `heavy_gate_holder.json`, `D3NEXUS_GATE_TURN_WAIT` default `7200`s, `flock` releases immediately on `SIGKILL`) and checks an unconditional automatic free-disk floor (`10.0 GiB` single, `20.0 GiB` when another heavy step holds a slot; override with `D3NEXUS_GATE_MIN_FREE_DISK_GB` or per-project `gate_min_free_disk_gb` in `.agents/quality/check_quality.json`; `host_low_swap_disk` blocks without starting commands and recommends `d3nexus worktree-gc` and `target/debug/incremental`). Rule B keeps `5.0 GiB` + memory pressure for non-gate callers.
- **Host busy & OOM-guard kills**: a heavy capability recorded `BLOCKED` with blocker code `host_busy` was not evaluated, because the host was overloaded when the run reached its first heavy capability. It is never a failed check: do not change code and do not start a fix round; on `load_ratio`, wait and run the gate again when the host is idle; on macOS `memory_pressure` (`[top RSS: ...]`), pressure does not decay by waiting — stop after 1 blocked run and ask Role 1.0 to free memory or approve `--host-memory-gate 4`. Verified `SIGKILL` kills correlated with `com.d3nexus.oom-guard` or low swap disk under memory pressure similarly surface as `BLOCKED` (`host_low_swap_disk` / `host_oom_guard_kill`), never product `FAIL`. See [Host load gate and worktree tokens](references/gate4-speed-guide.md#host-load-gate-and-worktree-tokens).
- **Split `coverage` vs `diff_coverage` & `base_ref_moved`**: Split manifests into `coverage` (no `{base_ref}`) and `diff_coverage` (`{base_ref}`). `--plan` emits a cache-invalidation warning when a heavy capability embeds `{base_ref}`, and `_capability_cache` reports miss reason `base_ref_moved` when base or merge-base advances.
- **Capability cache**: an optional top-level `capability_cache` map in a provider manifest (`closure`, optional `artifacts`, `required_outputs`, and `key_commands`; closure entries are mechanically derived tracked directories or files, never globs, and never caching SHA-stamped artifacts) lets an unchanged closure reuse an earlier PASS only when every `required_outputs` file or non-empty directory in the active worktree has the content that PASS was earned with (otherwise missing with `required_output_missing` or `required_output_changed` without partial writes). A hit reports `cache_hit: reused PASS from <sha>`; records live under `<git common dir>/d3nexus/quality-cache/`; profiles `scheduled` and `release` never read the cache.
- Before adding any additive manifest field (`capability_cache`, `proof_keep_globs`, `heavy_capabilities`, `test_state_isolation`, `verification_integrity`), grep repo-local manifest key whitelists (`xtask`, `buildSrc`, schema tests) so they accept it first. For live-backend or device E2E capabilities, preflight configured backend reachability before executing tests (see [Gate 4 Speed Guide](references/gate4-speed-guide.md) and [Worker Execution Rules](../dev-implementation/references/worker-execution-rules.md)).
- Before releasing a new `BLOCKED` manifest rule (such as `non_hermetic_test_closure`), run the validator against known Satellite manifests, or read the open migration cards of the affected Satellites, and state how a Satellite resolves a rule that contradicts its own document-reading tests or closure guards ([checklist](references/provider-registry-contract.md#releasing-a-new-blocked-manifest-rule)).

### Step 5: Deterministic Aggregation and Executive Report

Reduce validated results into a unified verdict (rendering `cache_hit` counts in `## Providers Summary` and a `## Check Details` table whenever any check is non-`PASS` or `cache_hit`):

```bash
python3 skills/quality_check/resources/scripts/aggregate_quality_results.py "<plan_json>" "<result_files...>" --markdown
```

Precedence policy:
$$\text{FAIL} > \text{BLOCKED} > \text{PASS}$$

1. **FAIL**: If any provider reported `FAIL`, the overall verdict is `FAIL`. All defects and blockers remain visible.
2. **BLOCKED**: If no failure occurred, but any required provider reported `BLOCKED` or failed reconciliation, the overall verdict is `BLOCKED`.
3. **PASS**: Granted if and only if every required provider passed.
4. **NOT_APPLICABLE**: An optional provider may be neutral if supported by applicability evidence. A required provider with only `NOT_APPLICABLE` checks is converted to `BLOCKED`.

### Step 6: Gate 4 Certification

Only an aggregated verdict of **PASS** bound to the candidate commit SHA qualifies for Gate 4 `🟢 LGTM`. On `epic`/`release` `PASS`, `verify_polyglot_registry.py` writes `build/quality/gate4_receipt.json` containing `repository_sha`, `verified_code_sha`, `code_tree_sha`, `base_ref`, `base_sha`, `merge_base_sha`, `base_mode` (`"pinned"` or `"branch"`), `landing_certified`, and `gate4_complete: false`. Passing `base_pin_sha` is valid for Pre-Review only (`base_mode: "pinned"`, `landing_certified: false`); `--finalize-pre-review` upgrades it to `base_mode: "branch"` / `landing_certified: true` only when live base and merge-base still match, otherwise refusing with `pinned_base_not_landing_certified` (same refusal on `--mark-gate4-complete`). A passing `pr` run writes a `pr` receipt (`profile: "pr"`) that `--mark-gate4-complete` refuses with `receipt_profile_not_epic`; only an `epic` receipt can be certified. Once full Gate 4 (`audit_epic.py`, `Integration results:`, `check_bdd_traceability.py tests --results`, and `@quality_check`) passes on a clean tree, certify the receipt (`gate4_complete: true`) via `--mark-gate4-complete`. Before the review the same checks end with `--mark-pre-review-complete`, which sets `pre_review_complete: true` only. After the review `--finalize-pre-review --epic-dir <epic_dir>` completes that receipt on a clean tree when only metadata changed; it runs `run_external_review.py check` and `audit_epic.py --require-proof` itself and refuses with `review_missing`, `review_check_failed` or `audit_epic_failed`. `--mark-gate4-complete` refuses such a receipt with `pre_review_receipt`, and a new `epic` run replaces it. When commits after a `gate4_complete` receipt touch only allowed review/ledger/docs metadata on a clean tree with unchanged `(base_sha, merge_base_sha)` and matching `code_tree_sha`, `--rebind-if-code-unchanged` re-binds `repository_sha` to `HEAD` in `< 2s` without re-running providers. In `enforce` mode both marks, `--finalize-pre-review` and `--rebind-if-code-unchanged` also require the proof receipt `build/quality/negative_proof.json` written by `d3nexus prove-tests`, and fail (a refused rebind returns `REBIND_INELIGIBLE` with the same `reason`) with `negative_proof_missing` when it is absent, unreadable or not a JSON object, `negative_proof_stale: receipt=<sha> head=<sha>` when its `code_tree_sha` differs from the fingerprint at `HEAD`, and `negative_proof_status_<status>` when its `status` is not `PASS` ([proof rules](../dev-implementation/references/gate4-semantic-integrity.md#negative-test-proof)). If an `epic` or `release` verdict is `FAIL` or `BLOCKED`, `verify_polyglot_registry.py` immediately unlinks any stale `build/quality/gate4_receipt.json` (preserving `pr` run isolation), renders the complete executive report detailing all blockers and warnings, and stops.

### Verification Integrity Switch

`.agents/quality/check_quality.json` accepts the optional top-level key `"verification_integrity"` with the value `"enforce"` or `"report"`; any other value is reported as `invalid_verification_integrity`. Only the exact value `"report"` selects `report` mode: a missing or unreadable file or key is `enforce`. In `report` mode the negative-test proof and the existing-test lock disclose and never block, Gate 4 certification and rebind skip the proof binding (a missing or stale receipt is accepted and the audit discloses it), and the human-read flag reads `yes` with `integrity-report-mode` whenever a check would have failed.

**Migration**: a project with an epic in flight sets `"verification_integrity": "report"` until that epic lands. In `enforce` mode a Gate 4 receipt certified by an earlier release cannot be rebound with `--rebind-if-code-unchanged` until `d3nexus prove-tests` has written a passing receipt, so the first Gate 4 after the upgrade takes the full path.

## Reference Contracts and Resources

- [Provider Registry Contract](references/provider-registry-contract.md): Format and rules for `.agents/quality/check_quality.json`.
- [Provider Result Contract](references/provider-result-contract.md): Schema and constraints for provider result documents.
- [Result Aggregation Contract](references/aggregation-contract.md): Deterministic precedence and status reduction model.
- [Executive Report Format](references/executive-report-format.md): Layout specification for pull request and Gate 4 reports.
- [Registry Schema](resources/schemas/check-quality.schema.json): Machine-readable JSON Schema for project registries.
- [Result Schema](resources/schemas/provider-result.schema.json): Machine-readable JSON Schema for provider results.
- [Contract Validator](resources/scripts/validate_quality_contract.py): Standard-library validator script and CLI.
- [Host Heavy-Capability Semaphore](resources/scripts/_host_heavy_semaphore.py): Stdlib `fcntl.flock` cross-repo semaphore (`K=4` default via `host_heavy_concurrency` / `D3NEXUS_HEAVY_QUALITY_SLOTS`, a core budget via `D3NEXUS_HEAVY_CPU_BUDGET`, `heavy_capabilities`, and `D3NEXUS_HEAVY_SLOT_HELD_DIR` re-entrancy guard).
- [Shared Provider Manifest Helper](resources/scripts/_provider_manifest_common.py): Shared additive v1 validation (`pool_mounts`, `standards_catalog`, `task_tier_b`, `triage_surfaces`, dual-floor coverage) and compact CLI output formatter.
- [Portable Diff-Coverage Engine](resources/scripts/check_diff_coverage.py): Stdlib multi-format (LCOV, Cobertura XML, JaCoCo XML) hunk-level diff-coverage and dual-floor verifier.
- [Aggregation Engine](resources/scripts/aggregate_quality_results.py): Result aggregation and markdown report engine.
- [Acceptance Suite](resources/scripts/test_quality_provider_acceptance.py): End-to-end multi-provider acceptance test suite.
