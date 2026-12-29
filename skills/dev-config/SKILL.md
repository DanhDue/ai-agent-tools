---
name: dev-config
description: Configures layered AI persona model bindings, presets, model catalogue aliases, turn budgets, pass limits, external review settings, profile-scoped low-quota mode, the pre-dispatch quota gate, the global agy profile pool, and pooled dispatch via dev_config.py. Use when inspecting or switching persona models, configuring pass limits or external review priority/providers/thresholds, toggling low-quota mode, managing agy profile pools, dispatching pooled tasks, or checking provider quota before lifecycle waves.
---

# dev-config

Manages four-persona bindings, independent pass limits, and external review settings across five precedence tiers (`scripts/personas.default.json` -> read-only `.devtool/review_config.json` legacy fallback -> `$REAL_HOME/.d3nexus/personas.json` -> `.agents/config/personas.json` -> CLI flags), plus the global `agy` profile pool (`$REAL_HOME/.d3nexus/agy_profiles.json` and `agy_profile_leases.json`) and isolated review runtime state (`.devtool/state/review_runtime.json`). See the human quick-guide at [dev-config-quick-guide.en.md](../../docs/dev-config-quick-guide.en.md).

## Invocation Mapping

Translate `/d3nexus:dev-config <args>` directly to:

```bash
python3 scripts/dev_config.py <args>
```

| Subcommand | Purpose |
|---|---|
| `status [--json]` | Print active preset, persona bindings with source layers, turn budget, pass limits (`review_limits` and `task_review_limits`), external review config (`review`), low-quota expiry, missing-CLI alerts, and legacy-setting warnings |
| `models [--persona P] [--json]` (alias `--models`) | List the merged model catalogue, allowed efforts, resolved IDs, `PATH` availability, and current persona users |
| `models add ALIAS --cli CLI --id ID [--efforts E1,E2\|none] [--quota-pool POOL] [--scope global\|project]` | Add or replace a catalogue alias without editing JSON (`cli` in `agy`, `claude`, `codex`, `kiro`; `--efforts` defaults to `none` for fixed-effort models; optional `quota_pool` in `argonWeekly`, `gemini5h`, `provider`) |
| `models remove ALIAS [--scope global\|project]` | Remove an alias from that layer (refused while any merged persona binding, fallback, or `review.providers.*` entry references it) |
| `preset NAME [--scope global\|project]` | Set `active_preset` (`default`, `gemini-saver`, `claude-hybrid`, `all-hydrogen`, `codex-kiro`, `all-claude`, `all-codex`); warns when project settings mask a global change |
| `--provider agy\|claude\|codex [--scope global\|project]` | One-command quick-setup that sets `active_preset` to the provider's mapped preset and prints the resulting bindings; warns per persona if an override or higher layer masks it |
| `set PERSONA MODEL [EFFORT] [--fallback MODEL] [--scope global\|project]` | Override `ai_architect_reviewer`, `orchestrator`, or `programmer` (positional form; `EFFORT` may be omitted for fixed-effort models with `efforts: ["none"]`) |
| `set PERSONA [--provider agy\|claude\|codex\|kiro] --model M [--effort E] [--fallback MODEL] [--scope global\|project]` | Flag form of `set`: `--model` is a catalogue alias or a model id, `--effort` may be omitted for fixed-effort models (`efforts: ["none"]`), and `--provider` checks that the model belongs to that CLI. Do not mix it with positional `MODEL EFFORT` |
| `reset [PERSONA] [--scope global\|project]` | Clear one or all persona overrides in the target layer |
| `low-quota on\|off [--for HOURS] [--profile NAME]` (alias `--low-quota`) | Toggle profile-scoped low-quota mode in the global layer (default 5 hours; halves the turn budget) |
| `checkpoint --turns N [--scope global\|project]` | Set `checkpoint_policy.max_orchestrator_turns_before_checkpoint` (default `8`) |
| `limits [--json]` | Display resolved pass limits (`max_task_review_passes` default `2`, `max_fix_passes` default `1`, `max_principal_review_passes` default `2`, `max_cross_model_review_passes` default `2`) and source layers |
| `limits [--task-review N] [--fix N] [--principal-review N] [--cross-model-review N] [--scope global\|project]` | Independently update one or more pass limits in the target layer (warns on `stderr` if project overrides mask a global write) |
| `limits reset [task\|fix\|principal\|cross-model\|all] [--scope global\|project]` | Clear one or all pass limit overrides in the target layer |
| `review status [--json] [--epic <epic_dir>]` (or `review`) | Show resolved external review `provider_priority`, provider model/effort/host bindings, `quota_thresholds`, runtime `last_used_provider`, and legacy warnings. `review --epic <epic_dir>` takes the design family from the `Design model` of that epic's HLD (else the architect binding) and prints `Excluded families:` with the source of each, plus a `Code review:` line when a code review excludes more |
| `review priority PROVIDER_LIST [--scope global\|project]` | Set shared `review.provider_priority` across `/principal-review` and `/cross-model-review` (comma- or space-separated subset of `claude`, `codex`, `kiro`, `agy`) |
| `review set PROVIDER --model M [--effort E] [--host URL] [--scope global\|project]` | Configure an external review provider (`claude`, `codex`, `kiro`, `agy`, `ollama`); `--model` accepts a catalogue alias (validated & `{effort}`-expanded) or raw model ID; `--host` applies only to `ollama`. For single-run `agy` profile pinning in `run_external_review.py run`, pass `--cli agy --profile <agy_profile>` |
| `review thresholds [--5h F] [--7d F] [--kiro-frac F] [--kiro-credits N] [--argon F] [--scope global\|project]` | Update `review.quota_thresholds` used by external review selection, `quota-check`, and `agy` pooled dispatch |
| `review reset [priority\|providers\|PROVIDER\|thresholds\|all] [--scope global\|project]` | Clear targeted external review overrides in the target layer and prune empty `review` objects |
| `review critic-priority --reset [--scope global\|project]` | Clear deprecated `review.critic_priority` under ADR 0002 (setting new entries is retired and exits `2`; cross-family routing partitions `review.provider_priority` automatically). `models`, `review` and `status` show model families and the `Cross-family review eligible:` line, see [critic-settings.md](references/critic-settings.md) |
| `quota-check [--personas P1,P2] [--json]` | Evaluate each persona's consumed quota pool against resolved `review.quota_thresholds` (both 5-hour and weekly Gemini windows for `agy`, and dry-run pool check when a pool is configured), surfacing `5h` and `7d` reset countdowns in `resets` (`--json`, preserving `quota_line` verbatim) and `; resets:` in text output; exits `0` when sufficient or `quota_unknown`, `2` when insufficient |
| `quota-check --review [--json]` | Say for each provider of `review.provider_priority` whether a review can start with it now (`<provider>: OK` or `<provider>: INSUFFICIENT [<reason>]`), as the preflight of the review runner answers, so like the start of a review it may renew a stored Claude login; exits `0` when at least one provider can run and `2` when none can; cannot be combined with `--personas` |
| `resolve PERSONA [--format json\|argv] [--mode read-only\|write]` | Print the resolved binding JSON or headless dispatch argv |
| `profiles list [--json]` | Show configured `agy` pool profiles, live leases, exhaustion resets, and cached quota |
| `profiles add NAME [--priority N] [--max-concurrent N] [--allow-concurrent-ag-run]` | Add an existing non-symlink `$REAL_HOME/antigravity_homes/NAME` directory to the pool |
| `profiles set (NAME\|--all) [--priority N] [--max-concurrent N] [--allow-concurrent-ag-run\|--exclusive]` | Update priority, concurrency (`0` disables the profile without removing it), or cross-host `ag_run` sharing (`--shared` alias) without disturbing live leases |
| `profiles remove NAME` | Remove a profile from the pool (refused while any live lease exists; release first) |
| `profiles release NAME [--force]` | Release leases on a profile (requires `--force` when a live lease is held) |
| `profiles clear [NAME]` | Clear exhaustion timestamps and cached quota for one or all profiles without modifying leases |
| `profiles probe [NAME]` | Probe quota for one or all pool profiles and refresh the sanitized cache |
| `profiles discover [--json]` | List the Antigravity profiles you could add to the pool (read-only; fetches no quota and writes nothing) |
| `dispatch --persona P [--mode write\|read-only] --prompt-file F --cwd D --log L [--epic E] [--task T] [--slot N] [--role orchestrator\|runner] [--wait SECONDS] [--min-free-disk GB] [--require-json] [--allowed GLOB]...` | Dispatch a persona task through the `agy` profile pool (or directly for `claude`/`codex`/`kiro`) and print JSON `DispatchResult`. `--wait` bounds queue/lease wait only (not `--timeout` execution runtime); `--min-free-disk` (or `D3NEXUS_DISPATCH_MIN_FREE_DISK_GB`) enforces a preflight and live free-disk floor. `--require-json` reports an answer without a JSON object as `no_summary`; `--allowed GLOB` (repeatable) replaces the `Allowed files` list that a write-mode run is checked against, which otherwise comes from the task file that `--epic` and `--task` name |
| `dispatch-wave --persona P [--mode write\|read-only] --jobs-file F [--epic E] [--wave K] [--role orchestrator\|runner] [--wait SECONDS] [--min-free-disk GB] [--require-json] [--allowed GLOB]...` | Run every job of one wave at the same time, each as a child `dispatch`, and print one JSON report (`results` ordered by slot). `F` is a JSON array of `{"slot": N, "task": T, "prompt_file": P, "cwd": D, "log": L}`, validated before anything starts. `--wait` bounds queue/lease wait only; `agy` with an empty pool runs the jobs one after another (`"concurrency": "serial"`). `--require-json` and `--allowed` reach every child. When a slot's worker ends, one line `[dispatch-wave] slot=<n> task=<task> exit=<code> status=<status> elapsed=<s>s log=<path>` goes to stderr, so the caller can review that slot before the wave ends; stdout stays one JSON report |

Default `--scope` is `global` for `preset`, `--provider`, `set`, `reset`, `models add`, `models remove`, `checkpoint`, mutating `limits`, and mutating `review` subcommands. Exit codes are `0` (success / sufficient or unknown quota), `1` (validation, usage, `task_failure` including `self_kill_suspected`, `low_disk`, `auth_expired`, `model_unavailable`, `preflight_failed`, `no_output`, `no_summary`, `scope_violation`, or `slot_busy` — a write-mode `dispatch` into a checkout another writer already holds), and `2` (insufficient quota, `no_profile`, or `quota_midrun`). `auth_expired` reports an actionable CLI login hint in `reason` and halts (checkpoint `model_unavailable`, record `--pending-decision`, stop — no in-session subagent fallback without Role 1.0 approval); headless dispatch unconditionally sets `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`. `dispatch-wave` exits `0` when every child exits `0`, `2` when any exits `2`, otherwise `1`. `no_output` is a run with a blank answer (reason `permission_denied` or `empty_reply`), `no_summary` is an answer without a JSON object under `--require-json`, and `scope_violation` is a changed file outside the allowed list, with nothing reverted. React to each status as the [reaction list](../dev-implementation/references/worker-execution-rules.md#reacting-to-a-dispatch-result) says. A write-mode `dispatch-wave` is refused as `low_disk` when one slot cannot fit above the free-disk floor and warns when not all slots fit; the need of a slot is the size of the caches copied from the epic worktree times 1.25 minus what the slot has built, and `D3NEXUS_DISK_SLOT_GB` (GiB for one slot, `0` turns the estimate off) replaces it. A running write worker has one record under `~/.d3nexus/workers/` (`D3NEXUS_WORKER_DIR` moves the folder); the next write dispatch into that checkout ends a worker whose supervisor is dead, and answers `slot_busy` when it cannot.

## Interactive `--models` Flow

When the user invokes `/d3nexus:dev-config --models` (or `/d3nexus:dev-config --models --persona <persona>`) with no write subcommand:

1. Run `python3 scripts/dev_config.py models --json` (adding `--persona <persona>` if supplied) and present the catalogue table.
2. Ask the user one multiple-choice question per target persona (`ai_architect_reviewer`, `orchestrator`, `programmer`, or only `<persona>` when `--persona` is set) listing valid `model` + `effort` pairs with the current binding listed first.
3. Ask whether to apply changes to `global` (default) or `project` scope.
4. Run `python3 scripts/dev_config.py set <persona> <model> <effort> --scope <scope>` for each selected persona.
5. Finish by running `python3 scripts/dev_config.py status` and showing the updated table.

## Setting a Provider, Model, and Effort

Flag form of `set` names the provider, the model, and the effort in one command:

```bash
python3 scripts/dev_config.py set programmer --provider kiro --model claude-sonnet-5.5 --effort high
python3 scripts/dev_config.py set programmer --provider agy --model hydrogen --effort xhigh
python3 scripts/dev_config.py set orchestrator orchestrator-argon
python3 scripts/dev_config.py set orchestrator --provider agy --model gemini-pro-orchestrator-g1-pro
python3 scripts/dev_config.py set programmer codex-gpt xhigh        # positional form, unchanged
```

- `--model` is resolved as a catalogue alias first, then as the `id` of a catalogue entry (with `{effort}` replaced by `--effort`). `--provider` must match the model's CLI. `--effort` / `EFFORT` is required for selectable-effort models (`hydrogen`, `argon`, `neon`, etc.) and defaults to `none` (omitting `--effort` on headless CLI dispatch) only when the model defines `efforts` as `["none"]`; mixing flag options with positional `MODEL EFFORT` exits `1`.
- `--provider` on `set` is an option of `set`. The top-level `--provider` quick-setup below still cannot be combined with a subcommand.
- **Pool-driven `agy` routing**: `agy` account selection is controlled exclusively by pool `priority` and `max_concurrent` (`profiles set` or the Task Dashboard `🔑 Agy Profile Pool` panel), while legacy `overrides.<persona>.profile` entries in `personas.json` are ignored with a warning in `status`.
- **Kiro Sonnet**: the catalogue ships `kiro-sonnet` (`claude-sonnet-5.5`, effort `high`). When every `agy` profile is out of quota, the exhaustion report offers `/d3nexus:dev-config set programmer kiro-sonnet high` next to the Codex option.
- To find profiles to add, run `profiles discover`, then `profiles probe NAME` and `profiles add NAME`. Discover reuses the profile discovery of `d3nexus:check-quota`, marks the host profile, and never fetches quota or unlocks a keychain.

## Provider Quick-Setup (`--provider`)

| `--provider` | Preset | `ai_architect_reviewer` (Role 2.1) | `orchestrator` (Role 2.2) | `programmer` (Role 2.3) |
|---|---|---|---|---|
| `agy` | `default` | `argon` `high` | `hydrogen` `high` | `hydrogen` `xhigh` |
| `claude` | `all-claude` | `claude-opus` `high` | `claude-sonnet` `high` | `claude-sonnet` `high` |
| `codex` | `all-codex` | `codex-gpt` `high` | `codex-terra` `medium` | `codex-terra` `medium` |

`--provider` writes only `active_preset` at the selected `--scope` (default `global`) without modifying `overrides`, `models`, `checkpoint_policy`, or `low_quota`.

## Presets and Quota Pools

| Preset | `ai_architect_reviewer` (Role 2.1) | `orchestrator` (Role 2.2) | `programmer` (Role 2.3) |
|---|---|---|---|
| `default` | `argon` `high` | `hydrogen` `high` | `hydrogen` `xhigh` |
| `gemini-saver` | `argon` `medium` | `hydrogen` `medium` | `hydrogen` `high` |
| `claude-hybrid` | `claude-opus` `high` | `hydrogen` `high` | `hydrogen` `xhigh` |
| `all-hydrogen` | `hydrogen` `xhigh` | `hydrogen` `high` | `hydrogen` `xhigh` |
| `codex-kiro` | `kiro-opus` `high` | `codex-gpt` `medium` | `codex-gpt` `xhigh` |
| `all-claude` | `claude-opus` `high` | `claude-sonnet` `high` | `claude-sonnet` `high` |
| `all-codex` | `codex-gpt` `high` | `codex-terra` `medium` | `codex-terra` `medium` |

- Built-in `agy` aliases added alongside `argon` and `hydrogen`: `neon` (`gemini-4-neon-{effort}`, selectable efforts `low`/`medium`/`high`/`xhigh`, pool `gemini5h`), `orchestrator-neon` (`gemini-pro-orchestrator-neon`, `efforts: ["none"]`, pool `gemini5h`), and `orchestrator-argon` (`gemini-pro-orchestrator-g1-pro`, `efforts: ["none"]`, pool `argonWeekly`).
- Kiro alias `kiro-sol` (`gpt-5.6-sol`, efforts `low`/`medium`/`high`/`xhigh`): in the catalogue, in no preset. `quota-check` and the reviewer preflight ask Kiro for its models and refuse a bound model that the plan lacks with `model not offered: <id>`.
- `resolve --mode read-only --format argv` prints a Kiro command that starts through `scripts/reviewer_sandbox.py`, because Kiro has no read-only mode. Run it as printed.
- `agy` models with `claude`, `sonnet`, `opus`, `haiku`, or `gpt` in the model ID consume `claude5h` (plus `claudeWeekly`); `agy` models with `argon` or `orchestrator` + `g1-pro` consume `argonWeekly`; other `agy` models consume `gemini5h`; standalone `claude`, `codex`, and `kiro` CLIs consume `provider`.
- When quota data is unreadable (`quota_unknown`), `quota-check` exits `0` and surfaces the warning without blocking; use `d3nexus:check-quota` for full multi-profile inspection.

## Agy Profile Pool and Pooled Dispatch

- **Allow-list (`$REAL_HOME/.d3nexus/agy_profiles.json`)**: An explicit priority-ordered list of `agy` profiles (empty by default). An empty pool dispatches once on the host profile serialized via an `O_CLOEXEC` `agy-direct-<host>.lock` (with `0s` nested fast-fail via `D3NEXUS_AGY_DIRECT_LOCK_HELD`).
- **Exclusive & Shared Leases (`$REAL_HOME/.d3nexus/agy_profile_leases.json`)**: By default, `ag_run` launches allow one exclusive lease per non-host profile and skip profiles with a resident IDE/CLI process, while `direct` launches on the host profile allow up to `max_concurrent` (default `2`) leases. Setting `allow_concurrent_ag_run: true` (per profile or top-level via `profiles set ... --allow-concurrent-ag-run`) applies `max_concurrent` across all host profiles and allows `ag_run cli` alongside a resident IDE. Stale leases expire by heartbeat age (`lease_ttl_seconds`, default `180`) or dead local owner PID.
- **Launch Safety**: Non-host profiles run via `zsh -ic 'ag_run "$0" cli "$@"'` only after preflight verifies `_ag_link_ok`, `_ag_rel_link`, and `ag_run` are defined; `HOME`, `AGY_PROFILE`, and `TMPDIR` are never exported in the calling process. When diagnosing shell helpers in `~/.zshrc`, inspect only allow-listed function names/lines — never dump whole rc files or rely on deny-list redaction.
- **Quota Windows, Bucket Isolation & Rotation**: Persona `dev_config.py dispatch` uses default `pool_order` selection with `required_model` entitlement filtering and fails fast on model/auth/unavailable errors (no automatic model fallback; pre-work quota or unrecognized-model errors with unchanged `HEAD` and `git status --porcelain`, ignoring `.vscode/settings.json`, rotate within the `agy` pool without setting `exhausted_until` on `model_not_offered`, while mid-work quota errors return `quota_midrun` exit `2` without retrying). By contrast, `run_external_review.py` leases `agy` pool profiles with `selection_strategy="max_headroom"` (`wait_seconds=0`), filtering by per-profile model entitlement (`availableModels`, `hasArgon`, `unavailable`) and matching the exact model quota bucket (`argonWeekly`, `gemini5h` + `geminiWeekly`, or third-party `claude5h` + `claudeWeekly`). When a `claude5h` review hits preflight or runtime third-party quota exhaustion, `agy_profile_pool.py` records a bucket-isolated cooldown under `bucket_exhausted["claude5h"]` in `agy_profile_leases.json` (cleared by `profiles clear`) without setting top-level `exhausted_until`, leaving Role 2.3 `programmer` (`gemini5h`) and `argonWeekly` dispatches unblocked.
- **Exhaustion Recovery**: When every profile is exhausted, `dispatch` returns `no_profile` (exit `2`) with an actionable report listing reset times, `/d3nexus:dev-config profiles clear`, and explicit `/d3nexus:dev-config set programmer ...` commands without ever switching models automatically.

## External Review Settings and Pass Limits

- **5-Tier Precedence (per key)**: `CLI flags > project (.agents/config/personas.json) > global ($REAL_HOME/.d3nexus/personas.json) > legacy (.devtool/review_config.json, read-only fallback) > kit defaults (scripts/personas.default.json)`.
- **Four Independent Pass Limits (`limits`)**: `max_task_review_passes` (default `2`, `>= 1`), `max_fix_passes` (default `1`, `>= 0` so `0` disables fix passes), `max_principal_review_passes` (default `2`, `>= 1`), and `max_cross_model_review_passes` (default `2`, `>= 1`).
- **Shared Priority, Cross-Family Partitioning, Pool Leasing & Provider Models (`review`)**: `review.provider_priority` (default `["claude", "codex", "kiro", "agy"]`) is shared by `/principal-review` and `/cross-model-review` and automatically partitioned cross-family first under `--auto-quota` (when all cross-family candidates are exhausted it falls back to a same-family reviewer with a warning, also on a load-bearing epic, which only `--strict-cross-family` stops with exit `3` instead). Each `review.providers.<cli>.model` resolves catalogue aliases (enforcing CLI ownership, expanding `{effort}`, and defaulting fixed-effort aliases such as `orchestrator-argon` to `effort: "none"`) or passes raw model IDs and Ollama tags through verbatim (`--host` applies only to `ollama`). `run_external_review.py` walks nested `(provider, profile)` candidates using `review.quota_thresholds`, `max_headroom` `agy` pool leases, per-model entitlement, and `argonWeekly` / `gemini5h` / `claude5h` bucket checks (`--model` requires single-provider mode and cannot be combined with `--auto-quota`), exiting `3` only when every eligible candidate pair is spent while persona `dev_config.py dispatch` retains fail-fast no-fallback semantics.
- **Runtime Isolation & Masking Warnings**: Writing to `--scope global` warns on `stderr` when `.agents/config/personas.json` masks the same limit or review key. Runtime `last_used_provider` state is written atomically to `.devtool/state/review_runtime.json`; `.devtool/review_config.json` is never auto-seeded or overwritten.
- **Cross-Family Eligibility & Deprecated `review.critic_priority`**: under ADR 0002, standalone critic accounts are retired and cross-family routing partitions `review.provider_priority` automatically by model family; legacy `review.critic_priority` entries load non-fatally with a deprecation warning and clear via `--reset` (setting new entries exits `2`). See [critic-settings.md](references/critic-settings.md).
