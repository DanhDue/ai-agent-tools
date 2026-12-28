# Provider Registry Contract

## Overview

The provider registry defines explicit dependency injection for quality verification in consumer repositories.
Instead of relying on central heuristics or first-match platform detection, each participating repository defines
its registered quality providers in `.agents/quality/check_quality.json`.

The contract is validated mechanically using [check-quality.schema.json](../resources/schemas/check-quality.schema.json)
and the contract validator script [validate_quality_contract.py](../resources/scripts/validate_quality_contract.py).

## Manifest Location and Structure

Every participating project defines `.agents/quality/check_quality.json` at the root of the repository:

```json
{
  "schema_version": 1,
  "providers": [
    {
      "id": "rust-core",
      "skill": "d3nexus:rust-quality-check",
      "required": true,
      "profiles": [
        "pr",
        "epic",
        "scheduled",
        "release"
      ]
    }
  ]
}
```

## Schema Specification

### Top-Level Fields

- `schema_version` (integer, required): Must be integer `1`. Unknown or unsupported schema versions fail closed.
- `providers` (array of objects, required): Non-empty array of registered quality providers.
- `pool_mounts` (array of objects, optional): Declarative worker-pool mount overrides (`{"path": "<rel>", "mode": "symlink|cow_copy", "optional": true|false}`, path-traversal guarded) consumed by `PoolWorkspaceStrategy`. `"mode": "symlink"` is forbidden on mutable build, lock, or coverage segments (`.gradle`, `.build`, `build`, `.dart_tool`, `target`) and produces `forbidden_symlink_pool_mount` (use `"mode": "cow_copy"` instead); `"symlink"` remains valid for read-only package stores such as `node_modules` and `Pods`.
- `host_heavy_concurrency` (integer `>= 0`, optional, default `4`): Cross-repo heavy capability slot cap (overridable via `D3NEXUS_HEAVY_QUALITY_SLOTS`). Within it the cores, memory and disk of the host decide ([How heavy steps share the host](gate4-speed-guide.md#how-heavy-steps-share-the-host)).
- `test_state_isolation` (string, optional, default `"shared"`): `"slot"` opts out of per-repository `run_task_checks.py` slot test-state serialization when fixtures isolate state by `D3NEXUS_WORKTREE_ID` / `D3NEXUS_SLOT`; `"shared"` or omitted serializes slot test rows.
- `verification_integrity` (string, optional, default `"enforce"`): `"enforce"` requires passing negative-test proof (`d3nexus prove-tests`) and existing-test lock compliance; `"report"` discloses without blocking during migration.

### Shared Provider Manifest Keys and Execution Semantics

All six stack provider manifests (`.agents/quality/<stack>-quality.json`) share these additive v1 keys and runner semantics:
- `heavy_capabilities` (array of strings, optional): Replaces the default heavy-slot capability list for host-load gating and fail-fast skipping.
- `capability_cache` (object, optional): Maps capability name to `{"closure": [...], "artifacts": [...], "key_commands": [[...]]}` (mechanically derived tracked paths, no globs, never caching SHA-stamped artifacts; bypassed in `scheduled`/`release`).
- `proof_keep_globs` (array of non-empty strings, optional): Replaces the stack's built-in manifest/lockfile globs kept at `HEAD` during `d3nexus prove-tests`.
- `test_suite_capabilities` (array of capability names, optional, Python manifest only): Names the capabilities that run the project's tests through a script, e.g. `["test"]`. When one is in the profile, the Python provider counts all downstream tests as covered. Otherwise a profile other than `pr` prints one `GATE_NOTE: <provider>:downstream_tests is not part of profile <profile>. ...` line when test files that import a changed module are left out, and puts the same text into the `warnings` of the provider. The line is no verdict: it changes neither the status nor the exit code of the gate.
- `fail-fast` / `skipped_after_failure`: In `pr` and `epic` profiles (unless `--no-fail-fast`), once a capability fails, subsequent heavy capabilities record `BLOCKED` with blocker code `skipped_after_failure` while the provider verdict stays `FAIL`.
- `host_busy`: When host CPU/memory load exceeds the load gate budget before a heavy capability starts, the capability records `BLOCKED` with blocker code `host_busy` (never a code failure; retry when host is idle).

### Provider Object Fields

- `id` (string, required): Stable unique identifier for the provider within the repository (e.g. `rust-core`, `mobile-shell`). Must match `^[a-z0-9_-]+$`.
- `skill` (string, required): Namespaced skill identifier invoked to execute quality checks (e.g. `d3nexus:rust-quality-check`).
- `required` (boolean, required): Explicit boolean indicating whether passing this provider is mandatory for overall gate success.
- `profiles` (array of strings, required): Non-empty array of supported quality profiles. Permitted values: `pr`, `epic`, `scheduled`, `release`.

## Contract Rules and Fail-Closed Semantics

1. **Strict Unknown-Field Rejection**: In schema version 1, any unrecognized top-level or provider field is rejected as `unknown_field` with status `BLOCKED`.
2. **Missing Manifest**: If `.agents/quality/check_quality.json` is missing or unreadable, the orchestrator returns `BLOCKED`. No platform heuristic or legacy fallback is attempted.
3. **Duplicate Provider IDs**: Duplicate provider identifiers are strictly forbidden and produce `duplicate_id` with status `BLOCKED`.
4. **Skill Resolution**: Every selected provider's skill must be discoverable in the active runtime. If an unresolvable skill is selected, validation returns `unresolved_skill` with status `BLOCKED`.
5. **Deterministic Ordering**: Execution order and report aggregation sort providers by `id` ascending, ensuring reproducible verdicts across parallel runs.
6. **Forbidden Mutable Symlink Pool Mounts**: Any `pool_mounts` entry with `"mode": "symlink"` whose path contains a mutable build, lock, or coverage segment (`.gradle`, `.build`, `build`, `.dart_tool`, `target`) is rejected as `forbidden_symlink_pool_mount` with status `BLOCKED` and recommends `"mode": "cow_copy"`.
7. **Known Satellite Manifests Validated Before a New `BLOCKED` Rule**: see [Releasing a New `BLOCKED` Manifest Rule](#releasing-a-new-blocked-manifest-rule).

## Releasing a New `BLOCKED` Manifest Rule

A manifest rule that ends in `BLOCKED` (for example `non_hermetic_test_closure`, which rejects a `docs` or `.devtool` prefix in `capability_cache.test.closure`) blocks every Satellite whose manifest already breaks it, on that Satellite's next gate run. Before releasing such a rule:

1. Run the validator of each affected stack (`validate_flutter_quality.py`, `validate_android_quality.py`, `validate_ios_quality.py`) against the known Satellite manifests, or read the open migration cards of the affected Satellites, and list every manifest the rule would block.
2. For each listed Satellite, state how it resolves a rule that contradicts its own document-reading tests or closure guards. For `non_hermetic_test_closure` the options are to move the document-reading test into a capability with no `capability_cache` entry (it then runs live and the closure no longer needs `docs` or `.devtool`), to point the test at a committed fixture inside the closure, or to update the closure guard together with the manifest in one migration. Putting the prefix back into the closure is not a resolution.
3. Release the rule only when every listed Satellite has its resolution recorded on a migration card.
