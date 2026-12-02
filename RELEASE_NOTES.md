# Release Notes: d3nexus v1.38.0

**Release Date:** December 2, 2026  
**Version:** `1.38.0`  
**Git Tag:** `v1.38.0`, `d3nexus--v1.38.0`

---

## Executive Summary

`v1.38.0` adds **Gate 4 Throughput** (`gate4_throughput`), the **Gate 4 host load gate** (`gate4_host_contention`) and **Lifecycle Token Economy** (`lifecycle_token_economy`). On the kit, Gate 4 fell from about 700 s to 118-138 s, and the first call of a headless Claude worker fell from about 48.4K to about 29.0K tokens of context. Gate 4 can now return `BLOCKED` with blocker code `host_busy` on an overloaded host; see Known limitations before updating a project that runs it.

---

## Gate 4 throughput

- **Fail-fast**: in profiles `pr` and `epic`, a provider skips its next heavy capability and every later one after a failure (`BLOCKED`, blocker code `skipped_after_failure`); `--no-fail-fast` restores the full run. Profiles `scheduled` and `release` always run everything. The web provider reports each web capability as its own step and follows the same rule.
- **Capability cache**: the optional top-level `capability_cache` manifest key (`closure`, `artifacts`, `key_commands`) reuses an earlier PASS while the tracked closure is unchanged; the six `*-quality.schema.json` files and the validators accept it. It is opt-in and no repository declares it yet. Repository-local validators must update their manifest key whitelist to accept `capability_cache` before a manifest declares it. See `skills/quality_check/references/gate4-speed-guide.md`, which also recommends manifest changes for `D3Nexus`, `lyrics-sync`, `nexus`, `android_digital_wallet` and `ios_digital_wallet`; this release changes none of them.
- **Gate order**: a passing `quality_check` profile `pr` run (the Pre-Review Gate) precedes `/cross-model-review`, and Gate 4 (profile `epic`) runs once on the converged SHA. A passing `pr` run writes a `pr` receipt in `build/quality/gate4_receipt.json`; only an `epic` receipt can be marked `gate4_complete`. At round 1, `run_external_review.py run --kind code` refuses a SHA without a passing `pr` or `epic` receipt in a repository with `.agents/quality/check_quality.json`; `--no-receipt-check` bypasses it.
- **`verify.sh` flags**: `--static-only` runs the static sections only; `--suites-only [--full] [--quiet]` runs the suite scheduler only, so the kit manifest runs every suite once per Gate 4.
- **`FIX_LOOP` breaker**: halts only on a repeat tagged `[INCOMPLETE_FIX]` or `[NEW_REGRESSION]` at a path fixed in the previous round, and prints the counted findings.
- **Telemetry**: under pytest or `VERIFY_SH_ACTIVE=1`, nothing is written to the `.devtool` of the kit's own checkout family. Finished quality runs older than 14 days are dropped on every write of `quality_active.json`.

---

## Gate 4 host contention

Plan `gate4_host_contention` stops heavy capabilities from starting on an overloaded host.

- **`host_busy`**: Gate 4 can now return `BLOCKED` with blocker code `host_busy`. This means the candidate was not evaluated: run the gate again later and never start a fix round for it. The summary says so.
- **How the gate works**: before the first heavy capability of a run starts, and after it holds its host heavy slot, the runner samples the 1-minute load divided by the CPU count and, on macOS, the memory pressure level, every 5 s. While the host is busy it waits and prints heartbeat lines ending in `[waiting for host load]`. The host is checked once per runner process: after it has been found idle, later heavy capabilities of the run start without another check.
- **Settings**: `D3NEXUS_HOST_LOAD_MAX` (default `1.0`, highest allowed load ratio; `0` turns the load signal off), `D3NEXUS_HOST_MEMORY_GATE` (default `2`; `0` off, `2` warning or above, `4` critical only) and `D3NEXUS_HOST_LOAD_WAIT` (default `600` seconds, one budget per runner process). Turning the gate off completely needs both `D3NEXUS_HOST_LOAD_MAX=0` and `D3NEXUS_HOST_MEMORY_GATE=0`. Set them on the command that runs the gate, not with `export` in a shell profile.
- **When it is off**: under `VERIFY_SH_ACTIVE=1` and pytest, unless `D3NEXUS_HOST_LOAD_MAX` or `D3NEXUS_HOST_MEMORY_GATE` is set explicitly, and inside a held heavy slot.
- **Worktree tokens**: child processes of the quality runner, of `run_task_checks.py` and of a kit dispatch get `D3NEXUS_WORKTREE_ID` (8 hex characters, unique per working tree on the host) and, in a pool slot worktree only, `D3NEXUS_SLOT`. A project can key shared test state on them; the kit does not do this for a project.
- **`VERIFY_SH_WORKERS`**: sets the number of suite workers of the kit's own `scripts/verify.sh` in place of the CPU count.
- **Worker rule**: "Waiting on Background Commands" in `skills/dev-implementation/references/worker-execution-rules.md` tells a worker to wait for the process to exit, read the exit code and then the log, never to wait on log text alone.

---

## Lifecycle token economy

Epic `lifecycle_token_economy`: measure what an epic costs in tokens and cut the fixed overhead of every session. Usage is in section 9 of `skills/dev-lifecycle/references/governance-checklists.md`.

- **Token report**: `d3nexus token-report --epic <slug>` (`scripts/token_report.py`) writes `.devtool/epic/<slug>/token_report.json` with calls, cached and uncached input, mean and peak context by role and persona. Every pool dispatch that names an epic appends a line to `.devtool/logs/dispatch_<slug>.jsonl`.
- **Compact `resume_context.py`**: the default output is the compact summary, at most 4096 bytes; `--full` prints the previous complete harvest, so a tool that parses the old output must pass `--full`. The state-writing modes (`--state`, `--gate`, `--checkpoint`, `--pending-decision`, `--clear-decision`) print one line.
- **`headless_flags`**: the new `personas.default.json` key appends `--strict-mcp-config --tools Bash,Read,Edit,Write,Glob,Grep,Skill` to headless Claude commands, and direct dispatch sets `D3NEXUS_HEADLESS=1` so the session-start hook stays silent. A headless worker then uses only those built-in tools and loads no MCP servers from settings. Measured first-call context on the reference host: about 48.4K tokens before, about 29.0K with the shipped flags (target at most 30K); the design-time measurement read 48,166 and 28,722. An empty list restores the previous command (`"headless_flags": {"claude": []}` in `.agents/config/personas.json` or `~/.d3nexus/personas.json`); `scripts/measure_headless_baseline.py --out <file>` re-measures on your host.
- **Slimmed skills**: `skills/task-observer/SKILL.md` (31,799 to 5,295 bytes) and `skills/subagent-driven-development/SKILL.md` (38,538 to 19,663 bytes) keep a stub and a link per section; the moved text lives in each skill's `references/`.
- **Not in this release**: the runner-first AUTO MODE moved to a follow-up epic. `lifecycle_token_economy` leaves `lifecycle_runner.py`, `rules/CRITICAL_RULES.md` and the two lifecycle skills unchanged. The goal of cutting cache-read tokens by at least 50% (G1) is not measured here; it is measured in that follow-up epic.

---

## Other changes

- **Epic HLD status checks** (`check_tasks.py`, `check_epic_readiness.py`, `dev-designer`): the status reader ignores `principal_review.md`, `cross_model_review.md` and `bdd_scenarios.md` and accepts `proposed`. Rule R7 of `check_epic_readiness.py` fails an HLD without a handoff whose `Status` does not start with `Draft`, `Design`, `Proposed`, `Planning`, `Planned`, `Queued`, `Todo`, `Backlog`, `Ready`, `Inception`, `Unstarted`, `In Progress`, `Done` or `Completed`. An epic still in Stage 2 needs one of these before readiness passes.
- **Undecodable receipts**: a `gate4_receipt.json` that is not valid UTF-8 is treated as corrupt when marking or rebinding and as no receipt by the review check, instead of raising.

---

## Key Highlights

### 1. Gate 4 Throughput (`gate4_throughput`, merge `be65de4d`)
- **Result**: kit Gate 4 from about 700 s to 118-138 s, against a goal of under 180 s. The epic has 8 tasks and 47 BDD scenarios.
- **Entry points**: `skills/quality_check/resources/scripts/verify_polyglot_registry.py`, `_capability_cache.py`, `skills/web-quality-check/resources/scripts/validate_web_quality.py`, `scripts/verify.sh`, `scripts/_state_envelope.py`.

### 2. Gate 4 Host Load Gate (`gate4_host_contention`, merge `16cb567b`)
- **Result**: on a settled host the kit's Gate 4 median is 116.1 s with the gate and 116.3 s without it (3 runs each). On a busy host the run ends with `BLOCKED` `host_busy` in about 1 s. Checking the host before every heavy capability was measured first and made Gate 4 76% slower (median 200.5 s against 113.6 s) because the run waited on the load of its own `test` capability; the shipped gate checks once per runner process.
- **Entry points**: `skills/quality_check/resources/scripts/_host_heavy_semaphore.py`, `scripts/_worktree_storage.py`, `scripts/agy_dispatch.py`.

### 3. Lifecycle Token Economy (`lifecycle_token_economy`, merge `732d47d1`)
- **Result**: headless worker first call from about 48.4K to about 29.0K tokens; compact `resume_context.py` output; two skills cut to stubs plus `references/`. The epic has 5 tasks and 27 BDD scenarios.
- **Entry points**: `scripts/token_report.py`, `scripts/resume_context.py`, `scripts/personas.default.json`, `scripts/measure_headless_baseline.py`, `hooks/session-start`.

---

## Known limitations

- **`host_busy` is routed by instruction only.** `skills/quality_check/SKILL.md`, the governance checklists and the Gate 4 reference of `dev-implementation` tell agents to wait and run the gate again and never to start a fix round. The lifecycle runner's own triage (`lifecycle_runner.py`) does not classify `host_busy` yet; that is an input of the follow-up runner-first AUTO MODE epic.
- **The load gate is on by default and was measured only on the kit.** A repository whose single Gate 4 run takes longer than the 600 s wait budget can return `BLOCKED` to a second, overlapping session.
- **Back-to-back runs wait.** A Gate 4 run started within about a minute of another heavy run on the same host waits for the 1-minute load to fall, typically 30 to 60 s.
- **The gate checks only before the first heavy capability.** It does not protect a capability that is already running, and load that another session adds later is not detected.
- **`capability_cache` is enabled in no repository yet.** The new gate order (`pr` before review, `epic` after convergence) had not been run on a real epic when this release was prepared.
- **Default heavy capabilities.** Without a `heavy_capabilities` list the heavy set is `test`, `test_unit`, `test_e2e`, `coverage`, `diff_coverage`, `acceptance`, `wasm` and `ffi`. A declared `heavy_capabilities` list replaces that set, so it must name every heavy capability.
- **Token economy G1 is not measured.** The 50% cache-read reduction goal is not measured in this release, and the runner-first AUTO MODE moved to a follow-up epic. The 29.0K figure is the first call of a headless worker, not the cost of an epic.
- **One kit test is load-sensitive.** `tests/test_tasks_dashboard_pool_persona_e2e.py` failed in four of four full `verify.sh` runs with `VERIFY_SH_WORKERS=6`, and alone in two of eight runs at a 1-minute load of 8 to 13. A `verify.sh` run on a loaded host can fail on it.

---

## Verifications & Quality Gates Passed

- `bash scripts/verify.sh --full`: **169 test suites PASS** in `120.62s` (`PASS — safe to publish`), run on `main` at `4cce8e1e` with these notes.
- `gate4_throughput`: 47 BDD scenarios; Gate 4 `PASS` on `8021a147`.
- `lifecycle_token_economy`: 27 BDD scenarios; Gate 4 `PASS` on `dbb2eacd` after one cross-model review round.
- `gate4_host_contention`: timings with and without the gate are in the Key Highlights above and in `docs/superpowers/plans/2026-12-02-gate4-host-contention.md`, section "Measured Results".
