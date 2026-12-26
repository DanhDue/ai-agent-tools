# Project Charter

Read when: you adopt or edit `.agents/config/charter.json`, interpret readiness rule `R10`, handle `load-bearing-path` in an audit or Gate 5 report, or evaluate and release a `BACK_PRESSURE:` check.

## Keys

The charter lives at `.agents/config/charter.json` in the repository root and is parsed solely by `scripts/project_charter.py`.

| Key | Required | Type and values | Default when the key is absent |
|-----|----------|-----------------|--------------------------------|
| `schema_version` | yes | integer `1` | — |
| `tier` | yes | `revival`, `greenfield`, `oss` or `client-production` | — |
| `load_bearing_paths` | no | list of globs | empty list |
| `behaviour_doc_paths` | no | list of globs | empty list |
| `max_epics_awaiting_finish` | no | integer, at least `1` | `3` |

Globs use the dialect of `task_contract.path_matches` (`**/`, `**`, `*`, `?`), matched against repository-relative paths. A boolean is not an integer.

Validation checks problems in this exact order and reports the first one:

1. `charter is not valid JSON`
2. `charter is not an object`
3. `missing key '<key>'`
4. `unknown key '<key>'`
5. `key '<key>' has the wrong type`
6. `schema_version must be 1`
7. `tier '<value>' is not one of revival, greenfield, oss, client-production`
8. `max_epics_awaiting_finish must be at least 1`
9. `'<key>' holds an empty glob`
10. `'<key>' holds an absolute glob: <glob>`

When the charter is valid, readiness rule `R10` prints:

```text
R10 NOTE charter: tier=<tier> load_bearing_paths=<n> behaviour_doc_paths=<n> max_epics_awaiting_finish=<m>
```

Any glob in `load_bearing_paths` or `behaviour_doc_paths` that matches no tracked file produces a warning:

```text
R10 WARN charter: glob matches no tracked file: <glob>
```

## Tiers

The four `tier` values declare what is at stake in the repository:

- `revival`: unlaunched, no users.
- `greenfield`: users do not depend on it yet.
- `oss`: published, others depend on it.
- `client-production`: someone else's business depends on it.

`tier` controls only the two effects of `client-production` below:

| Mechanism | `revival`, `greenfield`, `oss`, or no charter | `client-production` |
|-----------|-----------------------------------------------|---------------------|
| Queue at its limit, interactive mode | `warn` (exit `0`); Stage 3 may open | `stop` (exit `2`); Role 1.0 must release it |
| Queue at its limit, Full Auto Mode | `stop` (exit `2`) | `stop` (exit `2`) |
| Gate 2 `--by full-auto` stamp on an epic that may edit a load-bearing path | Allowed | Refused; Role 1.0 stamps Gate 2 |

On `client-production`, a `--gate 2 --by full-auto` stamp (including a re-stamp) is refused whenever any task mirror of the epic may edit a load-bearing path:

```text
Gate 2 --by full-auto refused: tier client-production and load-bearing paths in <stem>, <stem>; Role 1.0 stamps Gate 2 for this epic
```

A stamp `--by developer` is not checked. Tier has no other effect; the `review_tier` rule and the `load-bearing-path` reason code apply on every tier.

## Silence Is Stop

This rule is fixed by the kit; the charter has no key for it.

1. **An invalid charter stops.** Every consumer fails closed and never continues on defaults:
   - Readiness (`R10`) emits `R10 FAIL charter: <message of CharterError>`.
   - `audit_epic.py` exits with code `2` (`ContractError("charter: <message>")`) when the charter at `HEAD` is invalid.
   - `back_pressure.py` prints the error stop line and exits with code `2`, and cannot be released.
   - Full Auto refuses Gate 2 with `Gate 2 --by full-auto refused: charter: <message>`.
   - `critic_review.production_paths_changed` raises `RuntimeError("charter: <message>")` (surfaced in the audit as `critic-missing`).
   - `design_risks.evaluate` adds `R9 FAIL charter: <message>` on `migration` and `refactor` epics and skips oracle checks.
2. **An absent charter is said out loud.** Readiness prints `R10 PASS` and `R10 NOTE charter: absent`, the audit's `Load-bearing paths` section holds the single item `charter absent`, and `BACK_PRESSURE:` prints `tier=none`. Defaults then apply: no load-bearing paths, no behaviour-bearing documents, `max_epics_awaiting_finish` of `3`, and `warn` only in interactive mode.
3. **What the charter does not delegate is not the AI's to decide.** Under Full Auto Mode, Role 2.1 rules on halts in place of Role 1.0, except that a full awaiting-finish queue always stops for Role 1.0 on every tier, with or without a charter.

## Load-Bearing Paths

A path is load-bearing when a charter is present and either the path is `.agents/config/charter.json` itself or it matches any glob in `load_bearing_paths`.

- **Design time (`review_tier` rule, R10).** A task may edit a load-bearing path when `project_charter.first_load_bearing` returns one for its `Allowed files` entries (an entry marked `(new)` is tested literally; any other entry is resolved over tracked files with `path_matches` and as a directory prefix, or tested literally when nothing matches). Readiness skips task mirrors already marked `status: "done"` and fails any other matching task that is not `review_tier: "full"`:

  ```text
  R10 FAIL <task stem>: may edit load-bearing path <path> and is not review_tier "full"
  ```

- **Gate 4 audit section and reason code.** `audit_epic.py` prints a `Load-bearing paths` section between `Gate 5 items` and `Critic`. It checks the charter at both `merge_base` and `HEAD` (keeping whether the file existed at `merge_base` separate from whether it parsed, so repairing or deleting a broken base charter still lists `.agents/config/charter.json`). Each changed load-bearing path is listed as `<short sha> <path>` in commit order, or `(merge) <path>` when the net diff `merge_base..HEAD` changes a path not named by any listed commit. When neither side has a charter, the section holds `charter absent`. A non-empty path list appends the reason code `load-bearing-path` after the integrity codes and before `critic-concerns` or `critic-missing`, and writes the sorted unique paths to `epic_audit.json` under `load_bearing`. `Result:` and the exit code do not depend on the section.

- **Gate 5 sentence.** When a current `epic_audit.json` has a non-empty `load_bearing` list, the Gate 5 report prints:

  ```text
  This epic changed load-bearing paths; read these diffs line by line:
  - <path>
  ```

  `render_final_executive_report` prints these lines directly under `HUMAN_READ_REQUIRED:`. `render_unified_gate5_report` prints them per epic under its critic block, or `Load-bearing paths: unknown (no current audit receipt)` when no current receipt exists in that worktree. When a current receipt names a `head_sha` other than `HEAD`, both reports add `Load-bearing paths: commits after the audit at <sha> are not listed`.

## Behaviour-Bearing Documents

One shared classifier, `project_charter.is_production_path(path, charter, is_test)`, serves both `critic_review.production_paths_changed` (reading the charter at `HEAD`) and `design_risks._production_files` (reading the working-tree charter).

- A path is **never** production when it is under `.devtool/`, ends in `.vi.md`, or satisfies `is_test(path)`.
- Otherwise it is production when its lower-cased suffix is not one of `.md`, `.mdx`, `.rst`, `.txt`, `.adoc`, **or** when it matches a glob of `behaviour_doc_paths`.
- With `behaviour_doc_paths` declared, an epic that edits only declared documents requires a critic pass (otherwise `critic-missing` at Gate 4), and in a `migration` or `refactor` epic any task editing an existing declared document must be blocked by the oracle task (`R9`).
- The `unpinned` warning leaves out every path with a documentation suffix, declared or not, because `find_paired_test` only pairs files with matching suffixes.
- The negative proof (`audit_epic.py`, `unproven-production-change`) keeps its own documentation-suffix test and does not use `behaviour_doc_paths`.

## The Queue Check

Run the back-pressure check through `d3nexus back-pressure` (`scripts/back_pressure.py`):

```text
d3nexus back-pressure --epic <slug> [--release --confirm-text "<Role 1.0's words>"]
```

**What is counted.** The check reads both `.devtool/state/gate_ledger.jsonl` and `.devtool/GATE_LEDGER.md` in the primary checkout without modifying either file, merging rows by `(timestamp, epic, gate, commit)` in timestamp order and grouping slugs with `-` normalized to `_`. An epic is counted when its latest Gate 4 entry is not `REVOKED`, it has not landed, and its group differs from `--epic`. An epic has landed when the primary checkout holds its HLD (`.devtool/epic/<dir>/<dir>.md` or legacy `<dir>.en.md`) whose `Status` value starts with `done` (lower-cased after stripping backticks and quotes). An epic with a Gate 4 entry and no HLD in the primary checkout is counted until it merges or Role 1.0 revokes its Gate 4.

**Output.** Standard output prints exactly one line:

```text
BACK_PRESSURE: status=<ok|warn|stop> awaiting=<n> limit=<m> tier=<tier|none> epics=<slug,slug|none> release=<none|recorded>
```

On an error stop (invalid charter, unreadable or malformed ledger or release file, or outside a git repository), standard output prints `BACK_PRESSURE: status=stop awaiting=? limit=? tier=? epics=? release=none` and standard error prints the reason.

**Status table** (with `n = len(awaiting)`, `limit` from `max_epics_awaiting_finish` or `3`):

| Condition | `status` | Exit |
|-----------|----------|------|
| Charter invalid, ledger unreadable, or not a git repository | `stop` | `2` |
| `n < limit` | `ok` | `0` |
| `n >= limit`, tier is not `client-production`, Full Auto not armed | `warn` | `0` |
| `n >= limit`, tier is `client-production` or Full Auto armed, a matching release exists | `warn` | `0` |
| `n >= limit`, tier is `client-production` or Full Auto armed, no matching release | `stop` | `2` |

**Where it runs:**

1. **Gate 2 Unified Confirmation (Role 2.1):** the `BACK_PRESSURE:` line is quoted verbatim above the execution-mode menu.
2. **Fresh Stage 3 entry in `dev-implementation` (Role 2.2):** runs beside the pre-Stage-3 quota check (`warn` is quoted and work continues; `stop` stops). Not re-run on resume or per wave.
3. **Lifecycle runner (`lifecycle_runner.py`):** runs once per epic before `step_implementation`, after the Full Auto TTL check. A `stop` (or raised error) halts with `BACK_PRESSURE_STOP` and a `blocker` pending decision, leaving the stage at `implementation`.

**Releasing a full queue (`--release`).** Pass `--release` with non-blank `--confirm-text "<Role 1.0's words>"`. The command appends `{"timestamp", "epic", "awaiting": [...], "confirm_text"}` to `.devtool/state/back_pressure_releases.jsonl` in the primary checkout under the state lock, then re-evaluates and prints the line with `release=recorded`.

- A release matches when `epic` equals `--epic` (with `-` normalized to `_`) and the current awaiting list is a subset of the recorded list; if another epic joins the queue, the check stops again.
- `--release` exits `2` without recording when `n < limit` or on an error `stop`.
- `--release` records whenever the queue is full (`n >= limit`), including when status is `warn`, so Role 1.0 can record a release after a runner halt has disarmed Full Auto Mode, re-arm Full Auto Mode if desired, and re-run without `--reset-stage`.

## Adopting a Charter

1. Copy `templates/charter.json` to `.agents/config/charter.json`.
2. Set `tier` to match the repository (`revival`, `greenfield`, `oss`, or `client-production`) and adjust `max_epics_awaiting_finish` if `3` does not fit.
3. Keep `load_bearing_paths` short. List only paths whose mistakes cause real harm and deserve `review_tier: "full"` and a line-by-line Gate 5 diff read; a broad list makes every task `full` and removes the signal of `load-bearing-path`.
4. Add `behaviour_doc_paths` only for documents that carry executable behaviour or agent instructions (such as skill prompts or rules), leaving ordinary documentation out.
5. Run `d3nexus check-readiness <epic>` to confirm `R10 PASS` with no stale-glob warnings. The epic that introduces `.agents/config/charter.json` changes a load-bearing path and will carry `load-bearing-path` in its own Gate 5 report.

### Charter CLI (`d3nexus charter`)

Inspect, validate, or scaffold `.agents/config/charter.json` via `d3nexus charter` (`scripts/project_charter.py`):

- `d3nexus charter show [--repo <path>] [--json]`: prints the single-line charter summary or structured JSON payload (exits `1` on an invalid charter).
- `d3nexus charter validate [--repo <path>]`: validates `.agents/config/charter.json` fail-closed (exits `1` on `CharterError`).
- `d3nexus charter init [--repo <path>] [--tier <tier>] [--max-awaiting <int>] [--force] [--dry-run]`: scaffolds a stack-aware charter retaining only `load_bearing_paths` and `behaviour_doc_paths` globs matching at least one discovered file, including standalone Android Native (Gradle Kotlin DSL, `buildSrc`, `konsist-test`, Binary Compatibility Validator `api/` dumps) and standalone iOS Native (Tuist, SwiftPM, `ArchTests`, `.entitlements`) candidate globs alongside `PROJECT_RULES.md` and `.agents/rules/**` (auto-detecting `oss` for plugin checkouts and `client-production` otherwise; refuses to overwrite an existing charter without `--force`, exiting `2`).

### Pre-Flight Health Check (`d3nexus doctor`)

Run `d3nexus doctor [--repo <path>] [--base <ref>] [--live-quota] [--json]` (`scripts/doctor.py`) before opening a new epic or Stage 3 wave. It executes five local read-only checks in under 2 seconds (`charter`, `quality_manifests`, `workspace_hygiene`, `base_branch`, `review_and_quota` using cached SQLite quota unless `--live-quota` is passed) and ends with `DOCTOR: status=<ok|warn|fail> passed=<n> warned=<n> failed=<n> tier=<tier|none> base=<ref>` (exits `0` on `ok`/`warn`, `1` on `fail`, `2` on invalid flags).

### Post-Merge Drift and Threshold Advisor (`d3nexus tune`)

Run `d3nexus tune [--repo <path>] [--epics <n>] [--drift-threshold <m>] [--json]` (`scripts/tune_lifecycle.py`) after landing epics to inspect Comprehension Drift hotspots (production files modified in `>= m` recent epics without `docs/**` or `README.md` updates), `ADR 0002` review telemetry (`avg_code_rounds`, `unbacked_oppose_rate`, `round2_new_regressions`), and the `task-reviewer` signal: observation density, first-pass approvals and blockers. The approvals and blockers come from the `review` field of `.devtool/logs/dispatch_<epic>.jsonl`, which `dev_config.py dispatch` writes when an answer names a `verdict`; dispatches recorded before that field existed count as no review. It is strictly read-only, never opens or counts `*.vi.md` files, emits `TIGHTEN | HOLD` recommendations, and ends with `TUNE: status=<ok|attention> epics_analyzed=<n> drift_hotspots=<k> recommendations=<r>` (exits `0`, or `2` on invalid flags).
