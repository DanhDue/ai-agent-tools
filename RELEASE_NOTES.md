# Release Notes: d3nexus v1.46.0

- **Release Date:** December 17, 2026
- **Version:** `1.46.0`
- **Git Tag:** `v1.46.0`, `d3nexus--v1.46.0`

---

## Executive Summary

`v1.46.0` completes the lean Factory-inspired lifecycle consolidation across four epics, eliminating redundant review passes and post-convergence metadata commits while strengthening cross-family adversarial rigor, load-bearing path governance, worktree isolation, and sub-2-second pre-flight diagnostics:

- **`project_charter_backpressure`** introduces `.agents/config/charter.json` (`tier`, `load_bearing_paths`, `behaviour_doc_paths`, `max_epics_awaiting_finish`), readiness rule `R10`, `load-bearing-path` Gate 5 audit notices, Full Auto Gate 2 stamp guards, and the pre-Stage-3 `d3nexus back-pressure` queue check.
- **`verification_and_ledger_hardening`** makes gate-ledger scans purely read-only with chronological UTC sorting, extends built-in `proof_keep_globs` to nested Rust/Android/iOS workspaces, isolates per-signal host-load and memory gates under `VERIFY_SH_ACTIVE=1`, and exempts untracked `build/quality/`, `build/reviews/`, and `.devtool/logs/` receipts cleanly across review and Gate 4 checks.
- **`merged_red_team_review_consolidation` (`ADR 0002`)** folds the standalone `--kind critic` pass directly into two-round cross-family Principal and Cross-Model Reviews (`Position: approve | concerns | oppose`, `Strongest-Objection`, `Top-3-Risks`), fails closed (`exit 3`) when cross-family reviewers are exhausted on load-bearing epics, adds Round 2 Shared-State Symmetry, guards Full Auto Mode against non-critical false `oppose` halts, and drives Gate 5 Red-Team audit flags from a single SHA-bound `review_results.md` record.
- **`lean_factory_workflow_hardening`** centralizes selective `task-reviewer` gating in `scripts/_task_review_policy.py` (excluding ordinary docs outside `behaviour_doc_paths`), clamps external review watchdogs to `>= 1800 s`, isolates `<cwd>/bin` + `D3NEXUS_KIT` inside kit worktrees, fixes linked-worktree `resume_context.py --complete --workspace-root` with a cycle-free reentrant lock hierarchy, hardens `scripts/release.sh` with clean detached-worktree verification and `--local-only`, surfaces `5H`/`7D` quota reset countdowns, and ships three zero-overhead on-demand CLIs: `d3nexus charter`, `d3nexus doctor`, and `d3nexus tune`.

This release also resolves the four Known Limits documented in `v1.45.0`: skill and prompt files declared under `behaviour_doc_paths` now count as production paths; nested workspace manifests stay kept during `d3nexus prove-tests`; un-ignored `build/quality/` and `build/reviews/` directories no longer block review admission; and timing-sensitive reentrancy tests run in a dedicated serial tail of `scripts/verify.sh`.

---

## 1. Project Charters, Load-Bearing Paths & Queue Back-Pressure

A repository can now declare its risk tier, critical paths, behaviour-steering documentation, and Stage 4 review queue ceiling in `.agents/config/charter.json`:

```json
{
  "schema_version": 1,
  "tier": "client-production",
  "load_bearing_paths": [
    "crates/*/src/**/*.rs",
    "migrations/**",
    "shared-contracts/**"
  ],
  "behaviour_doc_paths": [
    "AGENTS.md"
  ],
  "max_epics_awaiting_finish": 3
}
```

- **Readiness rule `R10` (`check_epic_readiness.py`)**: validates `.agents/config/charter.json` fail-closed, warns when any glob matches zero tracked files, and fails any non-done task whose `Allowed files` may touch a `load_bearing_paths` glob unless that task carries `review_tier: "full"`.
- **Behaviour-steering documentation (`project_charter.is_production_path`)**: Markdown and prompt files matching `behaviour_doc_paths` (such as `skills/**/SKILL.md` and `rules/*.md` in this kit's own charter) are classified as production paths for review eligibility, `R9` oracle ordering, and `task-reviewer` module counting, while `.devtool/`, `*.vi.md`, tests, and negative-proof exemptions stay unchanged.
- **Load-bearing audit notice & Full Auto Gate 2 guard**: `audit_epic.py` evaluates both merge-base and `HEAD` charters, writes a `Load-bearing paths` section and `epic_audit.json["load_bearing"]`, appends `load-bearing-path` to `HUMAN_READ_REQUIRED:`, and prints `This epic changed load-bearing paths; read these diffs line by line:` at Gate 5. On `tier: "client-production"`, `resume_context.py --gate 2 --by full-auto` refuses autonomous Gate 2 stamping whenever any task touches a load-bearing path.
- **Queue back-pressure (`d3nexus back-pressure`)**: counts epics whose latest primary-checkout Gate 4 entry is not `REVOKED` and whose primary-checkout HLD `Status` does not start with `done` (default limit `3`). Reaching the limit warns (`exit 0`) on lenient tiers in interactive mode and stops (`exit 2`, `BACK_PRESSURE_STOP`) on `client-production` or under armed Full Auto Mode until Stage 4 lands or Role 1.0 records an explicit release:

  ```bash
  d3nexus back-pressure --epic <epic_slug>
  d3nexus back-pressure --epic <epic_slug> --release --confirm-text "<reason>"
  ```

---

## 2. Merged Two-Phase Cross-Family Reviews (`ADR 0002`)

Backed by the A/B consolidation benchmark (`docs/adr/0002-fold-critic-into-cross-family-reviews.md`), the standalone post-convergence critic pass is retired and folded directly into cross-family Principal and Cross-Model Reviews:

| Capability | `v1.45.0` | `v1.46.0` (`ADR 0002`) |
|---|---|---|
| Review passes & default round cap | 3 Principal + 3 Code + 2 standalone Critic passes | **2 Principal + 2 Code** two-phase cross-family passes |
| Candidate routing (`--auto-quota`) | Ordered strictly by `provider_priority` | **Cross-family first**; load-bearing exhaustion fails closed (`exit 3`) |
| Prompt structure | Single-phase contract audit | **Phase A (Red-Team)** (`Position`, `Strongest-Objection`, `Top-3-Risks`) + **Phase B (Contract & Traceability)** |
| Round 2 delta discipline | Regression & patch verification | Adds **Rule 4: Shared-State & Sibling-Reader/Writer Symmetry**; open `Important` blockers halt via `MAX_ROUNDS_BLOCKERS_REMAINING` |
| Full Auto `oppose` handling | `DESIGN_CRITIC_OPPOSE` halted on any `oppose` | **`REVIEW_OPPOSE_CRITICAL`** halts if and only if `Position: oppose` accompanies `>= 1` `Critical` finding |
| Post-convergence Git history | Extra `critic_review.json` / `critic_design.json` commits | **Zero post-convergence JSON commits**; single SHA-bound `review_results.md` record |

- **Audit reason codes (`audit_epic.py`)**: renders `### Red-Team Review` and emits `review-concerns`, `same-family-review`, and `review-missing` directly from `review_results.md` (honoring `Post-Sweep-SHA` after minor sweeps and falling back read-only to historical `critic_review.json` on older archived epics).
- **Stage 1 opt-in cross-family critique (`Observation 2417`)**: Role 1.0 remains the default second viewpoint at Gate 1; for high-stakes specs, `skills/dev-brainstorming/SKILL.md` documents opt-in pre-Gate-1 review via `run_external_review.py run --kind principal --doc <spec_path> --base <base_branch> --auto-quota`.

---

## 3. Verification, Gate Ledger & Clean-Tree Hardening

- **Nested built-in `proof_keep_globs` (`_stack_lifecycle_registry.py`)**: built-in Rust, Android, and iOS keep globs now use `**/.cargo/config.toml`, `**/gradle/**`, and `**/*.xcodeproj/**`, preserving both root and nested workspace build manifests during `d3nexus prove-tests` revert runs while keeping custom root-anchored slash globs untouched.
- **Read-only gate-ledger scan & UTC chronological sorting (`resume_context.py`, `back_pressure.py`, `check_tasks.py`)**: `scan_gate_ledger` merges `.devtool/state/gate_ledger.jsonl` and `.devtool/GATE_LEDGER.md` purely in memory (`open("r")` + best-effort `LOCK_SH`) without mutating files in read-only sandboxes, sorts timestamps chronologically in UTC across time-zone offsets, and fails closed (`exit 2`) in `back_pressure.py` on malformed timestamps.
- **Per-signal hermetic host gates & design-time `verify.sh` guard**: under `VERIFY_SH_ACTIVE=1` or pytest, `D3NEXUS_HOST_LOAD_MAX` and `D3NEXUS_HOST_MEMORY_GATE` each default independently to `0` unless explicitly set; `check_task_contract.py --design` and `check_epic_readiness.py` (`R1 WARN`) warn when task `RED`/`GREEN`/`REGRESSION` commands invoke full `scripts/verify.sh` without `VERIFY_SH_ACTIVE=1` or `--static-only`.
- **NUL-delimited receipt exemptions & Gate 4 metadata rebinding**: `run_external_review.py` uses `git status --porcelain -z --untracked-files=all` so untracked `build/quality/`, `build/reviews/`, and `.devtool/logs/` receipts never collapse into `?? build/` admission blocks, matching `verify_polyglot_registry.py` clean-tree and `--rebind-if-code-unchanged` rules.

---

## 4. Throughput, Worktree Isolation & Release Safety

- **Unified selective `task-reviewer` policy (`scripts/_task_review_policy.py`, `Observation 2392`)**: centralizes `ALLOWED_REVIEW_TIERS` (`"full"`, `"standard"`, `"skip"`), the canonical 4 `HIGH_RISK_LABELS` (`security`, `architecture`, `concurrency`, `contract`), `count_non_test_production_modules` (excluding ordinary docs outside `charter.behaviour_doc_paths`), and `needs_task_review`, with frontmatter `review_tier` validation enforced in `check_task_contract.py`.
- **External review watchdog & cold-start stability (`Observation 2422`)**: `lifecycle_runner.py` bootstraps `sys.path` automatically and clamps `--idle-timeout` forwarded to `run_external_review.py run` to `>= 1800.0 s`; `agy_dispatch.py` enforces a `>= 30.0 s` pre-first-byte `startup_idle` floor; and `scripts/verify.sh` runs timing-sensitive reentrancy suites (`TIMING_SENSITIVE_SUITES`) in a dedicated serial tail after parallel workers complete.
- **Kit worktree CLI isolation (`Observation 2423`)**: `agy_dispatch.inject_worktree_kit_env` (applied across `agy_dispatch.py` and `lifecycle_runner.py`) prepends `<cwd>/bin` to `PATH` and sets `D3NEXUS_KIT=<cwd>` exclusively inside kit worktrees so subagents run the worktree's `d3nexus` binary rather than an older globally installed plugin copy.
- **Linked-worktree `--complete` & cycle-free reentrant locks (`Observation 2424`)**: `resume_context.py --complete --workspace-root <worktree>` writes `PROJECT_LEDGER.md` and `docs/superpowers/*` inside the linked worktree while keeping the primary checkout clean, and `resume_context.file_lock` is now reentrant (`RLock` + depth-counted `flock`) with `.memory.lock -> .envelope.lock` ordering enforced everywhere.
- **Clean-worktree release verification & `--local-only` (`scripts/release.sh`)**: stages only explicit release artefacts (`plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.codex-plugin/plugin.json`, `CHANGELOG.md`, `RELEASE_NOTES.md`), verifies the exact candidate release tree inside a clean temporary detached `git worktree` when exempted bookkeeping files are dirty (failing closed on unexempted dirty files unless `--allow-dirty` is specified), and supports `--local-only` for local tag + plugin sync without `git push`.

---

## 5. On-Demand Factory Operational CLIs & Quota Reset Visibility

Three zero-overhead operational subcommands are now available in `bin/d3nexus`:

```text
d3nexus charter show [--repo <path>] [--json]
d3nexus charter validate [--repo <path>] [--json]
d3nexus charter init [--repo <path>] [--tier <oss|client-production|internal-tool|spike>] [--force] [--dry-run] [--json]
d3nexus doctor [--repo <path>] [--base <ref>] [--live-quota] [--json]
d3nexus tune [--repo <path>] [--epics <N>] [--drift-threshold <M>] [--json]
```

- **`d3nexus charter`**: inspects, validates, and scaffolds stack-aware `.agents/config/charter.json` files across Rust, Python, Flutter, Web, and plugin repositories, emitting only globs that match tracked files (`0` unmatched-glob warnings). Single-repo `check-tasks` cards now display `Charter: tier=<tier> | Back-Pressure: <status> (<awaiting>/<limit>)`.
- **`d3nexus doctor` (`Observation 2402`)**: runs five sub-2-second local read-only checks (`charter`, `quality_manifests` including `coverage_floors.json`, `standards_catalog.json`, `semver-baseline.json`, and `relocation_shims.json`, `workspace_hygiene`, `base_branch`, and `review_and_quota` with offline cached quota by default or `--live-quota`) and ends with `DOCTOR: status=<ok|warn|fail> ...`.
- **`d3nexus tune`**: performs strictly read-only post-merge telemetry analysis over Comprehension Drift hotspots, `ADR 0002` review rounds (`avg_code_rounds`, `unbacked_oppose_rate`, `round2_new_regressions`), and `task-reviewer` observation density without opening `*.vi.md` or mutating the tree, ending with `TUNE: status=<ok|attention> ...`.
- **Quota reset countdowns (`Observation 2418`)**: `dev_config.py quota-check` includes `5h`/`7d` reset timestamps (`resets` in `--json`, preserving `quota_line` verbatim), and `resume_context.py` records cached SQLite `quota_snapshot` metadata on gate and checkpoint heartbeats with zero network calls.

---

## 6. What to Do After Updating

1. **Refresh installed plugins on each machine**:
   - **Claude Code**:
     ```bash
     claude plugin marketplace update danhdue-agent-tools
     claude plugin update d3nexus@danhdue-agent-tools
     ```
   - **Antigravity**:
     ```bash
     git -C ~/.gemini/config/plugins/d3nexus pull --ff-only
     ```
   - **Codex**:
     ```bash
     codex plugin marketplace upgrade danhdue-agent-tools
     codex plugin add d3nexus@danhdue-agent-tools
     ```
   - **Kiro CLI**:
     ```bash
     kiro-cli powers install https://github.com/DanhDue/ai-agent-tools.git
     ```
   Reload the IDE window or start a fresh CLI session afterwards so `1.46.0` skills and rules load.
2. **Clean up legacy `--kind critic` hooks and `review.critic_priority` (`ADR 0002`)**:
   - Remove any custom script calls to `run_external_review.py run --kind critic`, `critic-eligibility`, or `critic-decision` (they now exit `2` with migration guidance).
   - Existing `review.critic_priority` settings load with a non-fatal deprecation notice; clear them at your convenience with:
     ```bash
     python3 <kit>/scripts/dev_config.py review critic-priority --reset --scope global
     ```
3. **Scaffold `.agents/config/charter.json` and run `d3nexus doctor` in consumer repositories**:
   ```bash
   d3nexus charter init --repo /path/to/repo --tier client-production
   d3nexus doctor --repo /path/to/repo
   ```
   Ensure any unpackaged task touching a `load_bearing_paths` glob sets `review_tier: "full"`, and ensure landed primary-checkout HLDs carry `- **Status**: Done` so `d3nexus back-pressure` accurately reflects active awaiting epics.

---

## Verifications & Quality Gates Passed

- **Full kit verification (`scripts/verify.sh`)**: **258 active test suites PASS** across Sections `01`–`51` (`PASS — safe to publish`), verified inside a clean detached release worktree via `scripts/release.sh`.
- **Epic Gate 4 & Negative-Test Proof certifications (`--profile epic`)**:
  - `project_charter_backpressure`: `GATE_VERDICT: PASS`, `NEGATIVE_PROOF: status=PASS`, all `test_pcb_*.py` unit, git, readiness `R10`, back-pressure, runner, and E2E suites green.
  - `verification_and_ledger_hardening`: `GATE_VERDICT: PASS`, `NEGATIVE_PROOF: status=PASS`, all `test_vlh_*.py` suites green.
  - `merged_red_team_review_consolidation` (`ADR 0002`): Cross-Model Review converged in 2 rounds (`Position: approve`), `NEGATIVE_PROOF: status=PASS`, `EPIC_AUDIT: result=PASS`, `GATE_VERDICT: PASS`, Section `50` (`test_mrtr_*.py`) green.
  - `lean_factory_workflow_hardening`: Cross-Model Review converged in 2 rounds (`Position: approve`, `Strongest-Objection: none`, `Verdict: PASS (0 findings)`), `NEGATIVE_PROOF: status=PASS` (`6/6` proven), `24/24` BDD scenarios covered, `EPIC_AUDIT: result=PASS`, `GATE_VERDICT: PASS`, Section `51` (`test_lfwh_*.py`) green.
- **Observations closed and archived**: `#2391`, `#2392`, `#2402`, `#2415`, `#2417`, `#2418`, `#2422`, `#2423`, and `#2424`.
