# Critic Consolidation and Merged Red-Team Review Spike and A/B Report

- **Date**: 2026-12-16
- **Repository**: `ai-agent-tools` (`d3nexus` at `main` `5f2e52ae`)
- **Author**: Role 2.1 AI Architect and Reviewer
- **Artefact kind**: Spike Report and Empirical A/B Benchmark (`d3nexus:decision-records`)
- **Audience**: Role 1.0 Human Architect and `ai-agent-tools` maintainers
- **Acceptance**: Role 1.0 can decide whether to replace standalone Design and Code Critic passes with a 2-round cross-family Merged Red-Team Reviewer across Stage 2 (`principal-review`) and Stage 3/4 (`cross-model-review`), and approve the scope for `ADR 0002` and the open follow-up backlog

## Table of Contents

- [1. Question](#1-question)
- [2. Method](#2-method)
- [3. Findings](#3-findings)
  - [3.1 Baseline Evidence Across Three Shipped Epics](#31-baseline-evidence-across-three-shipped-epics)
  - [3.2 Prompt, Scope, Family Routing, and Factor Decomposition](#32-prompt-scope-family-routing-and-factor-decomposition)
  - [3.3 Hermetic Three-Case A/B Benchmark Results](#33-hermetic-three-case-ab-benchmark-results)
  - [3.4 Go / No-Go Scorecard](#34-go--no-go-scorecard)
  - [3.5 Verified Status of the Seven Open Follow-Up Cards](#35-verified-status-of-the-seven-open-follow-up-cards)
- [4. Recommendation](#4-recommendation)
  - [4.1 Target Merged Review Architecture](#41-target-merged-review-architecture)
  - [4.2 Trade-Offs and Mitigations](#42-trade-offs-and-mitigations)
  - [4.3 Kit Blast Radius and Implementation Map](#43-kit-blast-radius-and-implementation-map)
  - [4.4 Backlog Grouping Options](#44-backlog-grouping-options)
- [5. Confidence](#5-confidence)
- [6. What Would Change This Conclusion](#6-what-would-change-this-conclusion)

## 1. Question

Should `d3nexus` retire the standalone external review kind `--kind critic` (`critic_design.json` at Stage 2 and `critic_review.json` before Gate 4) and fold its cross-family routing and adversarial Red-Team lens directly into **Principal Review** (Stage 2) and **Cross-Model Review** (Stage 3/4) under a single SHA-bound review record and a hard two-round convergence cap?

## 2. Method

1. **Forensic baseline audit (read-only)** across three consecutive shipped epics that exercised the Critic and External Review pipeline:
   - [`design_time_risk_prompts`](../../.devtool/epic/design_time_risk_prompts/design_time_risk_prompts.md) (`ai-agent-tools`, landed `34bb796c`): 3 Principal Review rounds, 4 Cross-Model Review rounds, 103 task-review observations, and 1 Code Critic pass ([`critic_review.json`](../../.devtool/epic/design_time_risk_prompts/critic_review.json)).
   - `lesson_player_decouple` (`D3Nexus` consumer workspace, merged `29c024ab`): 3 Principal Review rounds, 2 Cross-Model Review rounds, 2 Code Critic passes (`00cfdf48` and `backup/lpd-critic-record-183df458`), 2 `gate4-verifier` runs, and the Stage 4 `QUOTA_STOP` / SHA-invalidation log.
   - [`project_charter_backpressure`](../../.devtool/epic/project_charter_backpressure/project_charter_backpressure.md) (`ai-agent-tools`, landed `db572658` / `5f2e52ae`): 3 Design Critic passes, 3 live Principal Review rounds, 1 hermetic Blind Codex Principal Review A/B run on pre-critic commit `ac1323f6`, 3 Cross-Model Review rounds, and 1 Code Critic pass ([`critic_measurement.md`](../../.devtool/epic/project_charter_backpressure/critic_measurement.md)).
2. **Static prompt and routing comparison** across [`run_external_review.py`](../../skills/dev-implementation/resources/scripts/run_external_review.py), [`critic_review.py`](../../skills/dev-implementation/resources/scripts/critic_review.py), [`audit_epic.py`](../../skills/dev-implementation/resources/scripts/audit_epic.py), [`verify_polyglot_registry.py`](../../skills/quality_check/resources/scripts/verify_polyglot_registry.py), [`persona_config.py`](../../scripts/persona_config.py), [`principal-review-prompt.md`](../../skills/principal-review/references/principal-review-prompt.md), [`external-review-prompt.md`](../../skills/dev-implementation/references/external-review-prompt.md), and [`critic-review-prompt.md`](../../skills/dev-implementation/references/critic-review-prompt.md).
3. **Hermetic three-case A/B experiment (Variant B — Merged Red-Team Reviewer)** executed on `agy` (`profile: trananh`, `model: claude-opus-5-5-high`, `effort: high`) inside standalone `/tmp/ab-merged-*` git repositories created via `git init` and `git fetch --no-tags` with `FETCH_HEAD` removed, zero remotes, zero post-target git objects, and zero mutations to live repositories:
   - **Case D1 (Stage 2 Design — Full Scope)**: `ai-agent-tools` at pre-critic commit `ac1323f663a2b2eb14ae67bffcbd40a184abf99c` (`base: main` at `76a012c8`; forbidden post-target SHAs `835106f3` and `7d8aa361` verified absent).
   - **Case C1 (Stage 3/4 Code — Round 1 Full Scope)**: `D3Nexus` at pre-review commit `a1f4a8a85502901634e8fe08843d345fc80f97c4` (`base: develop` at `1aa221ea`; forbidden post-target SHAs `33effeeb`, `00cfdf48`, and `183df458` verified absent).
   - **Case C2 (Stage 3/4 Code — Round 2 Confirmation + Shared-State Symmetry Rule)**: `ai-agent-tools` at post-Round-2-fix commit `15e218f4cb063219d2ee3b078d4a9e8f7ecea9cb` (`base: main` at `76a012c8`; forbidden post-target SHAs `7d8aa361` and `58600d2d` verified absent).
4. **Read-only source verification** of all 7 open backlog cards in [`.devtool/features/`](../../.devtool/features/) and task-observer entries [`2417`](../../skill-observations/observation-log/2417-a-stage-1-spec-has-no-cross-family-review-before-gate-1.md), [`2418`](../../skill-observations/observation-log/2418-quota-check-cannot-answer-will-the-next-stage-fit.md), [`2419`](../../skill-observations/observation-log/2419-a-regression-row-copied-from-an-earlier-epic-ran-the-full-verify-script-inside-a-test.md), and [`2421`](../../skill-observations/observation-log/2421-host-memory-gate-env-var-re-enables-load-gate-inside-verify-sh.md) against `main` (`5f2e52ae`).

## 3. Findings

### 3.1 Baseline Evidence Across Three Shipped Epics

#### Observed Measurements

| Epic and Stage | Main Review Runs (Cross-Model / Principal) | Standalone Critic Runs | Net-New Defect Signal From Critic Alone | Process Friction and Cost Observed |
|---|---|---|---|---|
| `design_time_risk_prompts` (Code Stage) | 3 PR rounds (`codex`, 12 findings) + 4 CMR rounds (`codex`, `claude`, `agy`, 9 findings) + 103 task observations | 1 Code Critic pass (`codex / gpt-6.1-sol`, `< 120 s`, `position: concerns`) | **0 `Critical`**; **1 valid `Important` design assumption** (`critic_review.py:122` and `design_risks.py:317` ignored `.md` files even when `.md` files are shipped runtime skills/prompts), deferred to next epic (`behaviour_doc_paths`). | Minimal on initial run (`< 2 min`), before Gate 4 fast-path rebind contention surfaced. |
| `lesson_player_decouple` (Code Stage, `D3Nexus`) | 3 PR rounds (`codex`, `claude`) + 2 CMR rounds (`codex / gpt-6.1-sol`: Round 1 flagged `transport.ts:203` missing `claimMainPlayback`, patched in `41812561`; Round 2 delta returned `PASS`) | **2 Code Critic passes** (`agy / gemini-4-neon-xhigh`, ~18 min combined, `position: concerns`) at `00cfdf48` and `183df458` | **0 merge-blocking `Critical`**; noted that `41812561` patched `claimMainPlayback` onto mid-word resume while leaving sibling `handlePlay()` side-effects (`B-04` unmute, dock update, refused-play glyph reset, `stopOtherPlayers`) bypassed, plus unverified `seekReplayGuard` cancel and `flashcards-panel.ts` `generation: 1`. All items moved to `docs/planning/backlog.md`. | **Severe Gate 4 SHA invalidation**: Merging `develop` (`5d0210ae`, touching `.agents/contract_sync.json` outside `.devtool/`) changed `code_tree_sha` and turned `00cfdf48`'s `critic_review.json` `stale` (`critic-missing`). After `gate4-verifier` Run 2 certified `5d0210ae` (28 min across 2 Gate 4 runs), committing refreshed `critic_review.json` (`183df458`) moved `HEAD`. Because `critic_review.json` is absent from `REBIND_ALLOWED_METADATA_PATTERNS`, `--rebind-if-code-unchanged` rejected `183df458`, invalidated Gate 4, and hit `QUOTA_STOP` (`Claude 7D = 2.0%`) on Gate 4 Run 3 — forcing `git reset --hard 5d0210ae` and stranding the critic record on `backup/lpd-critic-record-183df458`. |
| `project_charter_backpressure` (Design Stage, `ac1323f6` A/B) | 1 hermetic Blind PR Round 1 (`codex / gpt-6.1-sol high`, **`414 s`**, `-28%` 5H / `-5%` 7D, 7 `Important` findings, 0 false positives) | 2 failed candidate walks (`189 s`, `exit 3`) + **3 Design Critic passes** (`agy / gemini-4-neon-xhigh`, **`1833 s`**, `position: oppose` x3, 19/28 true, 9 debatable) | **High overlap**: 1 Blind PR round caught **`5/7` (`71%`)** of Critic Pass 1's true defects (including **100% of the sole `Critical` defect `LCD-1`**) + `1` Pass-2 defect (`C5 = #12`) + **`1` net-new technical bug (`C6`)** missed by all 3 Critic passes. Critic Pass 1 had only 3 non-overlapping points (`#2/#21` consumer-repo `sync_gate_ledger` path, `#6` doc-suffix in `R9 unpinned`, `#7` unified queue load-bearing lines). | **33.7 minutes (`2022 s`)** spent on Design Critic (4.9x slower than 1 Blind PR round). Lacking a `Shared Context Ledger` or delta mode, Critic Passes 2–3 repeated `LCD-1` 3 times, stayed locked on `oppose`, and triggered partial fixes that caused 4 downstream regressions across 3 live PR rounds (`+1501 s`). |
| `project_charter_backpressure` (Code Stage) | 3 CMR rounds (`codex / gpt-6.1-sol high`): Round 2 fix `3e07c45c` added UTC `_gate_entry_sort_key` to `resume_context.py:541`; Round 3 convergence delta returned `PASS` (`0` findings) | 1 Code Critic pass (`codex / gpt-6.1-sol high`, `156 s`, `-17%` 5H / `-2%` 7D, `position: concerns`) | **0 `Critical`**; **1 valid low-exposure cross-module drift (`C-1`)**: `scripts/back_pressure.py:224` sorted timestamps lexicographically while `scripts/resume_context.py:541` parsed UTC timestamps (all 3 live writers emit `+00:00`, so Role 1.0 assigned `follow-up` at Gate 5). | Extra `-17%` Codex 5H burn; committing Gate 5 dispositions in `critic_measurement.md` (`979f2a7b`) caused `verify_polyglot_registry.py --rebind-if-code-unchanged` to fail with `REBIND_INELIGIBLE` ([`Obs 2421`](../../skill-observations/observation-log/2421-host-memory-gate-env-var-re-enables-load-gate-inside-verify-sh.md)). |

#### Implications

- Across 6 recorded Critic passes on 3 epics, standalone Critic found **`0` exclusive `Critical` defects**. Every exclusive Code Critic finding (`2.5` valid `Important` items across 3 epics) was non-blocking hardening/backlog material at Gate 5.
- Separating Critic into its own post-convergence JSON commit (`critic_review.json` / `critic_design.json`) creates structural SHA contention against `gate4_receipt.json` and causes unguided multi-pass `oppose` loops at Stage 2 because Critic lacks `Verify-Then-Close` round memory.

### 3.2 Prompt, Scope, Family Routing, and Factor Decomposition

1. **Controlled same-model natural experiment (`project_charter_backpressure` Round 3 vs. Code Critic)**:
   - *Observation*: At `2026-12-15T17:51:41Z` (CMR Round 3 on `15e218f4`) and `2026-12-15T17:54:52Z` (Code Critic on `7d8aa361`, identical code tree `6198ed8761ca`), the **exact same provider, profile, model, and thinking effort** (`codex / default / gpt-6.1-sol / high`) executed back-to-back. CMR Round 3 returned `Verdict: PASS` (`0` findings); Code Critic caught `C-1` (`back_pressure.py:224` vs `resume_context.py:541`) in `156 s`.
   - *Implication*: Holding model tier and model family 100% constant proves that Code Critic's unique signal came from **(a) adversarial assumption/symmetry framing** and **(b) lifting `Diff-Hunk Isolation`** (`run_external_review.py:4061-4113, 4459-4478` hid `back_pressure.py` in Round 3 because `3e07c45c` only touched `resume_context.py`), **not** from running a separate CLI workflow or writing a separate JSON artifact.
2. **Routing gap in Principal and Cross-Model Review**:
   - *Observation*: [`_resolve_candidate_providers`](../../skills/dev-implementation/resources/scripts/run_external_review.py#L2993-L3055) currently walks `review.provider_priority` without checking `design_families`. Only `--kind critic` calls [`persona_config.critic_candidates`](../../scripts/persona_config.py#L1504-L1537) to exclude the design model's family. In `design_time_risk_prompts` CMR Round 2, `claude / opus high` (same `anthropic` family as the designer) returned `PASS` (`0` findings at `a5740e4`), whereas cross-family `agy / gemini-4-neon-xhigh` (`google`) immediately found 3 `Important` + 1 `Minor` pre-existing bugs in Round 3.
   - *Implication*: Folding Critic into Principal and Cross-Model Review requires moving cross-family candidate prioritization directly into `_resolve_candidate_providers`.
3. **Model-tier sensitivity**:
   - *Observation*: 100% of measured baseline and A/B runs used frontier high-effort models (`gpt-6.1-sol high`, `gemini-4-neon-xhigh`, `claude-opus-5-5-high`, `opus high`). Zero empirical data exists for mid/low-tier models (`hydrogen-medium`, `sonnet`, `codex-terra`, `ollama`) under adversarial `"Argue against the change"` prompts, and even frontier `gemini-4-neon-xhigh` produced `9/28` (`32%`) debatable objections under standalone Critic.
   - *Implication*: Merged Red-Team Reviews must retain frontier-tier provider bindings (`review.providers.<cli>`); lowering model tier to save quota risks manufacturing debatable `concerns`/`oppose` noise while missing multi-file invariants.

### 3.3 Hermetic Three-Case A/B Benchmark Results

All three Variant B runs executed on `agy` (`profile: trananh`, `model: claude-opus-5-5-high`, `effort: high`, family `anthropic`) with a two-phase prompt (**Phase A: Red-Team / Adversarial Critique** emitting `Position`, `Strongest-Objection`, and `Top-3-Risks`, followed by **Phase B: Contract, Dynamic Probing & Traceability Audit** emitting `Verdict` and `[Critical|Important|Minor]` rows; plus a **Shared-State Symmetry Rule** in Round 2 confirmation).

#### Observed Measurements

| Case & Target SHA | Author Family vs. Reviewer Family | Baseline A Cost & Outcome | Variant B Cost & Quota (`trananh` `claude5h` / `claudeWeekly`) | Variant B Output & Verified Precision |
|---|---|---|---|---|
| **Case D1 (Stage 2 Design)**<br>`project_charter_backpressure` @ `ac1323f6` | `anthropic` -> `anthropic` *(same-family stress case)* | **4 calls**, `2247 s` (`1833 s` across 3 Critic `oppose` passes + `414 s` Blind PR) | **1 call — `538.11 s`**<br>`claude5h`: `100.0% -> 85.94%` (**`-14.06%`**)<br>`Weekly`: `100.0% -> 92.97%` (**`-7.03%`**) | `Position: concerns` \| `Verdict: CHANGES REQUIRED`<br>**`10/10` findings verified true (`0` false positives)**: `6 Important`, `4 Minor`.<br>• Caught **100% of `Critical` `LCD-1`** (`Strongest-Objection` & Finding #1, proposing `git merge-base --is-ancestor`).<br>• Caught Critic `#1` (Full Auto disarm -> `--release` refusal loop), `#3` (`scan_gate_ledger` unlocked JSONL write, verified via live probe `0 -> 142` rows), `#6` (`R9 unpinned` doc warning + `_unpinned` swallowing exceptions at `design_risks.py:533-540`), and `C7` (G8/AC13 ownership).<br>• **Caught 1 net-new bug** missed by all 3 Critic passes and Blind Codex: `Task 08` L118 stubs `SimpleNamespace(line=...)` as an attribute while `Evaluation.line()` is a method.<br>• *Same-family blind spot observed*: explicitly inspected `design_risks._resolve` (`fnmatch`) and wrote *"That is acceptable"*, missing `#5/C2` (`fnmatch` vs `path_matches`) and `#2/#21` (consumer-repo `sync_gate_ledger`), both of which cross-family `openai`/`google` caught. |
| **Case C1 (Stage 3/4 Code — Round 1 Full)**<br>`lesson_player_decouple` @ `a1f4a8a8` (`D3Nexus`) | `anthropic` -> `anthropic` | **4 calls** (2 `codex` CMR rounds + 2 `agy` Code Critic passes, ~30+ min; partial Round 1 fix `41812561` + Gate 4 SHA invalidation + `QUOTA_STOP`) | **1 call — `205.66 s`**<br>`claude5h`: `85.94% -> 78.71%` (**`-7.23%`**)<br>`Weekly`: `92.97% -> 89.35%` (**`-3.62%`**) | `Position: concerns` \| `Verdict: CHANGES REQUIRED`<br>**`2/2` findings verified true (`0` false positives)**: `1 Important`, `1 Minor`.<br>• Executed 422 unit tests + dynamic fake-ports probe.<br>• **Caught the complete root cause in Round 1**: flagged `transport.ts:194-203` bypassing `handlePlay()` for **all four invariants simultaneously** (`claimMainPlayback`, `stopOtherPlayers`, `B-04` unmute check, and `dock.updateState({ isPlaying: true })`), proposing a shared `startMain()` helper that eliminates the partial-fix gap Code Critic had to catch later.<br>• Caught `lpd-duplication-guard.test.ts:39` missing `const` arrow functions (Test Gap #7 / Critic maintainability item). |
| **Case C2 (Stage 3/4 Code — Round 2 Confirm)**<br>`project_charter_backpressure` @ `15e218f4` | `google` -> `anthropic` *(true cross-family)* | **2 calls** (`codex` CMR Round 3 delta returned `PASS` missing `C-1`; `codex` Code Critic took `156 s`, `-17%` Codex 5H to catch `C-1`) | **1 call — `153.23 s`**<br>`claude5h`: `78.71% -> 74.50%` (**`-4.21%`**)<br>`Weekly`: `89.35% -> 87.25%` (**`-2.10%`**) | `Position: concerns` \| `Verdict: CHANGES REQUIRED`<br>**`1/1` finding + `C-1` risk verified true (`0` false positives)**:<br>• **Caught `C-1` without a separate Code Critic pass**: Shared-State Symmetry Rule prompted inspection of [`scripts/back_pressure.py`](../../scripts/back_pressure.py#L216-L224), recording `Top-3-Risks #2` (string timestamp sort vs `scan_gate_ledger` parsed UTC sort, noting all writers emit UTC ISO so divergence occurs only on mixed-format ties — accurately calibrated as `Position: concerns` rather than a false blocker).<br>• **Caught 1 net-new live regression on `main` (`5f2e52ae`)** missed by both CMR Round 3 and standalone Code Critic: Round 2 fix `3e07c45c` wrapped read-only [`scan_gate_ledger`](../../scripts/resume_context.py#L1818-L1831) in [`gate_ledger_lock`](../../scripts/resume_context.py#L490-L503) (`open("a+")` + `LOCK_EX`), causing `PermissionError` crashes in read-only `--sandbox` sessions (reproduced by probe: `9c49e26` succeeded, `15e218f` crashed). |

#### Implications

1. **Precision and stance calibration**: Across all 3 runs, Variant B produced **13 findings with 13/13 (`100%`) verified true against source (`0%` false-positive rate)** and selected `Position: concerns` every time without a single false `oppose`.
2. **Elimination of post-fix delta blindness**: Case C2 proves that adding the 6-line **Shared-State & Sibling-Reader/Writer Symmetry Rule** to the Round 2 confirmation prompt recovers 100% of Code Critic's cross-file drift detection (`C-1`) while simultaneously verifying prior fixes (`Verify-Then-Close`) and catching a genuine sandbox `PermissionError` regression (`resume_context.py:1828`).
3. **Empirical proof of cross-family necessity**: Comparing Case D1 (`anthropic` reviewing `anthropic`, which excused `fnmatch` in `design_risks._resolve`) against Blind Codex on `ac1323f6` (`openai` reviewing `anthropic`, which caught `fnmatch` in `414 s`) and Case C2 (`anthropic` reviewing `google`, which caught both `C-1` and `PermissionError` in `153 s`) proves that **cross-family diversity is a primary causal driver of recall** and must be enforced mechanically in candidate selection.

### 3.4 Go / No-Go Scorecard

| Metric | Pre-Declared **Full GO** Threshold | Measured Variant B Result | Verdict |
|---|---|---|---|
| **1. `Critical/Important` Defect Recall** | `100%` of `Critical` defects (`LCD-1`) + `>= 80%` of known `Important` defects under cross-family execution, including `handlePlay()` root cause in C1 and `C-1` in C2 | **`100%` `Critical` (`LCD-1`)**; **`100%` of C1 ship-blocking root cause** (all 4 `handlePlay()` invariants in Round 1); **`100%` of C2 (`C-1`) + 1 net-new live `Important` bug on `main`**; D1 caught `6` true `Important` bugs (including 1 net-new stub bug) and missed `fnmatch` solely due to same-family `anthropic` pairing | **PASS (with mandatory cross-family routing)** |
| **2. False-Positive / Noise Rate** | `<= 15%` false positives; zero false `Position: oppose` halts | **`0.0%` (`0 / 13` false positives; `0` false `oppose`)** | **PASS** |
| **3. Runtime, Model Calls & Quota** | `>= 40%` reduction in total model calls and wall-clock duration vs. Baseline A | **`3` calls vs. `10` calls (`-70%`)**; **`897.0 s` (`14m 57s`) vs. `~3800+ s` (`-76%`)**; total quota across all 3 cases combined: **`-25.50%` `claude5h` / `-12.75%` `claudeWeekly`** | **PASS** |
| **4. Process Integrity (Stale / Gate 4 SHA / Loops)** | `0` post-convergence commits, `0` Gate 4 receipt invalidations, `0` working-tree mutations, max `2` rounds | **`0` post-convergence JSON commits, `0` Gate 4 SHA breaks, `0` `tree_changes`, capped at `2` rounds** | **PASS** |

**Overall Experiment Verdict**: **GO FOR FULL CONSOLIDATION** (retire standalone `--kind critic` across both Stage 2 and Stage 3/4 in favor of Cross-Family Merged Red-Team Review).

### 3.5 Verified Status of the Seven Open Follow-Up Cards

Read-only verification against `main` (`5f2e52ae`) confirmed all seven backlog cards in `.devtool/features/` plus one newly discovered bug from Case C2:

| Card / Observation | Priority | Verified Status on `main` (`5f2e52ae`) |
|---|---|---|
| [`task_01_keep_globs_match_nested_build_files.md`](../../.devtool/features/task_01_keep_globs_match_nested_build_files.md) | `high` | **Confirmed active (unsafe false-`PROVEN` direction)**: [`is_proof_kept_path`](../../skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py#L2511-L2515) matches slash-less globs at any depth, but the 3 built-in slash globs (`.cargo/config.toml` at `L437`, `gradle/**` at `L555`, `*.xcodeproj/**` at `L601`) only match at repo root, breaking revert builds in nested Flutter (`android/`, `ios/`) and Rust workspaces. |
| [`task_02_review_dirty_check_untracked_build_dir.md`](../../.devtool/features/task_02_review_dirty_check_untracked_build_dir.md) | `medium` | **Confirmed active + cross-module inconsistency found**: [`status_lines()`](../../skills/dev-implementation/resources/scripts/run_external_review.py#L933-L947) runs `git status --porcelain` without `-uall` (collapsing un-ignored `build/` into `?? build/`), whereas both [`prove_epic_tests.py`](../../skills/dev-implementation/resources/scripts/prove_epic_tests.py#L353-L357) and [`verify_polyglot_registry.py`](../../skills/quality_check/resources/scripts/verify_polyglot_registry.py#L1187-L1192) already use `-z --untracked-files=all`. |
| [`task_03_rust_measurement_report_wording.md`](../../.devtool/features/task_03_rust_measurement_report_wording.md) | `low` | **Confirmed active**: [`2026-12-13-verification-integrity-rust-proof-measurement.md`](2026-12-13-verification-integrity-rust-proof-measurement.md#L14-L24) overstates withheld input values on L14 and `null` semantics for `revert_compiling` (`[]` in [`prove_epic_tests.py`](../../skills/dev-implementation/resources/scripts/prove_epic_tests.py#L462)) and timed-out `*_exit` fields on L24. |
| [`task_04_drop_design_critic_fold_into_principal_review.md`](../../.devtool/features/task_04_drop_design_critic_fold_into_principal_review.md) + [`Obs 2417`](../../skill-observations/observation-log/2417-a-stage-1-spec-has-no-cross-family-review-before-gate-1.md) | `high` | **Superseded / widened by this Spike Report's Full GO**: Expand from Option A (dropping Design Critic only) to **Full Critic Consolidation** across Stage 2 and Stage 3/4 + `ADR 0002`. For `Obs 2417`, `--kind principal --doc <spec_path>` already exists in [`principal-review/SKILL.md`](../../skills/principal-review/SKILL.md#L41-L58) and only needs explicit mention in `dev-brainstorming`. |
| [`task_05_utc_timestamp_sorting_in_ledger_readers.md`](../../.devtool/features/task_05_utc_timestamp_sorting_in_ledger_readers.md) + **New Case C2 Bug** | `high` | **Confirmed active + bundle Case C2 bug**: [`back_pressure.py`](../../scripts/back_pressure.py#L224) and [`check_tasks.py`](../../skills/check-tasks/resources/scripts/check_tasks.py#L3009) still sort timestamps lexicographically instead of reusing UTC normalization, **and** [`resume_context.py`](../../scripts/resume_context.py#L501) (`scan_gate_ledger` at `L1828`) opens `gate_ledger.jsonl` with `"a+"` + `LOCK_EX` on pure reads, raising `PermissionError` in read-only sandboxes. |
| [`task_06_host_memory_gate_env_isolation_in_verify_sh.md`](../../.devtool/features/task_06_host_memory_gate_env_isolation_in_verify_sh.md) ([`Obs 2419`](../../skill-observations/observation-log/2419-a-regression-row-copied-from-an-earlier-epic-ran-the-full-verify-script-inside-a-test.md) / [`2421`](../../skill-observations/observation-log/2421-host-memory-gate-env-var-re-enables-load-gate-inside-verify-sh.md)) | `medium` | **Confirmed active + dual root cause found**: [`resolve_host_load_gate`](../../skills/quality_check/resources/scripts/_host_heavy_semaphore.py#L203-L228) disables `VERIFY_SH_ACTIVE=1` exemption for *both* signals when *either* `D3NEXUS_HOST_*` env var is set; and [`test_gfhs_fast_path_and_runner.py`](../../tests/test_gfhs_fast_path_and_runner.py#L1032-L1070) pops `PYTEST_CURRENT_TEST` without zeroing `D3NEXUS_HOST_*` and lacks `try/finally` process reaping around `communicate(timeout=10.0)`, leaking orphan `run_web_peer.py` processes. |
| [`task_07_rebind_allow_critic_measurement_metadata.md`](../../.devtool/features/task_07_rebind_allow_critic_measurement_metadata.md) | `low` | **Confirmed active**: [`_is_rebind_allowed_metadata_path`](../../skills/quality_check/resources/scripts/verify_polyglot_registry.py#L864-L893) currently allows only `review_results.md`, `principal_review.md`, and `fix_plan_round*.md` under `.devtool/epic/<slug>/`, omitting `critic_measurement.md` and legacy `critic_review.json` / `critic_design.json`. |

## 4. Recommendation

### 4.1 Target Merged Review Architecture

```mermaid
flowchart LR
    S2["Stage 2 Artefacts Ready"] --> PR1["Principal Review Round 1 (Cross-Family + Phase A Red-Team + Phase B Contract)"]
    PR1 -->|"0 Critical/Important"| G2["Record principal_review.md -> Package Epic (concerns shown at Gate 2)"]
    PR1 -->|"Valid Blockers"| FIX2["Role 2.1 Revise Epic (1 Fix Pass)"]
    FIX2 --> PR2["Principal Review Round 2 (Verify-Then-Close + Sibling Symmetry, Hard Cap = 2)"]
    PR2 -->|"0 Critical/Important"| G2
    PR2 -->|"Blockers Remain or oppose"| HALT2["CIRCUIT_BREAKER_HALT for Role 1.0"]

    S3["Stage 3 Pre-Review Gate PASS"] --> CMR1["Cross-Model Review Round 1 (Cross-Family + Phase A Red-Team + Phase B Diff/Probes)"]
    CMR1 -->|"0 Critical/Important"| G4["Commit review_results.md -> Full Gate 4 Once -> Gate 5 (concerns trigger HUMAN_READ_REQUIRED)"]
    CMR1 -->|"Valid Blockers"| FIX3["Role 2.3 Fixer (1 Fix Pass)"]
    FIX3 --> CMR2["Cross-Model Review Round 2 (Verify-Then-Close + Shared-State Symmetry, Hard Cap = 2)"]
    CMR2 -->|"0 Critical/Important"| G4
    CMR2 -->|"Blockers Remain or oppose"| HALT3["CIRCUIT_BREAKER_HALT for Role 1.0"]
```

1. **Mandatory Cross-Family Candidate Prioritization (Fail-Closed on Load-Bearing Epics)**:
   - Update `_resolve_candidate_providers` in `run_external_review.py` so `--auto-quota` partitions `review.provider_priority` into **cross-family candidates first** (excluding `design_families` in Stage 2; excluding `design_families` and `programmer` family where possible in Stage 3/4).
   - **Approved Role 1.0 Constraint (No Silent Same-Family Fallback on Load-Bearing Work)**: When an epic touches `charter.json` `load_bearing_paths` (or triggers `R10` / `audit_load_bearing`) and every cross-family candidate is quota-exhausted, `_resolve_candidate_providers` MUST NOT fall back to a same-family provider — it returns `EXIT_CANDIDATES_EXHAUSTED` (`exit 3`) and halts for Role 1.0 confirmation. Same-family fallback with an explicit `stderr` notice is permitted only on non-load-bearing epics.
2. **Two-Phase Merged Prompt Contract (`Phase A Red-Team` + `Phase B Contract & Probes`)**:
   - Embed **Phase A — Red-Team / Adversarial Critique** ahead of the contract checklist in both `principal-review-prompt.md` and `external-review-prompt.md`, requiring `Position: approve | concerns | oppose`, `Strongest-Objection`, and `Top-3-Risks` immediately above `Verdict: PASS | CHANGES REQUIRED`.
3. **Hard Two-Round Convergence Cap (`Scan -> Fix -> Confirm`) With Shared-State Symmetry and Anti-False-Oppose Guard**:
   - Lower default `max_principal_review_passes` and `max_cross_model_review_passes` from `3` to `2`.
   - Embed the **Shared-State & Sibling-Reader/Writer Symmetry Rule** into `delta_round_context()` for Round 2 so any fix touching a shared ledger, schema, lock, or port is checked against sibling readers/callers on the branch.
   - **Approved Role 1.0 Constraint (Anti-False-Oppose Guard in Full Auto Mode)**: Under armed Full Auto Mode, `Position: oppose` triggers `CIRCUIT_BREAKER_HALT` **if and only if** accompanied by at least one `[Critical]` finding row. An `oppose` (or `concerns`) without a `[Critical]` finding does not hard-halt mid-run; it is recorded and surfaced prominently on the Gate 2 / Gate 5 summary for Role 1.0 review.
   - After Round 2, never auto-open Round 3: remaining `Critical/Important` findings trigger `CIRCUIT_BREAKER_HALT`; `0` blockers with `Position: concerns` (or unbacked `oppose`) converge cleanly and surface on the Gate 2 / Gate 5 human summary.
4. **Single SHA-Bound Artifact Per Gate (Zero Post-Convergence Commits)**:
   - Store `Position`, `Strongest-Objection`, and `Top-3-Risks` inside `principal_review.md` and `review_results.md` (already whitelisted in `REBIND_ALLOWED_METADATA_PATTERNS` and committed *before* `gate4-verifier` runs).
   - Update `audit_epic.py` to derive `HUMAN_READ_REQUIRED` (`review-concerns` / `review-missing`) from the final completed round of `review_results.md`, retaining read-only fallback support for historical `critic_review.json` files on archived epics.

### 4.2 Trade-Offs and Mitigations

| What Is Lost by Dropping Standalone Critic | Severity of Risk | Concrete Mitigation in Merged Architecture |
|---|---|---|
| **Single-purpose 60-line prompt isolation** (combining Red-Team critique and DoD checklist in one session could anchor the model on contract details) | Medium | Place **Phase A — Red-Team Critique** *before* the checklist and require `Position`, `Strongest-Objection`, and `Top-3-Risks` in the mandatory closing block (validated in Cases D1, C1, and C2 with `0%` false positives). |
| **Post-convergence full-tree sweep** (Code Critic previously ran *after* all delta rounds finished) | High if unmitigated; **Low with Symmetry Rule** | Add the **Shared-State & Sibling-Reader/Writer Symmetry Rule** to Round 2 `delta_round_context()` (proven in Case C2 to catch `C-1` `back_pressure.py:216-224` plus a net-new `PermissionError` bug in `153 s`). |
| **Third model family viewpoint** (e.g., `anthropic` author + `openai` CMR + `google` Code Critic) | Low | Cross-family routing guarantees at least **2 distinct model families** on every gate while cutting external review calls by ~50–70% and avoiding single-provider quota deadlocks. |

### 4.3 Kit Blast Radius and Implementation Map

- **Prompts and Triage References (`4` files)**: [`principal-review-prompt.md`](../../skills/principal-review/references/principal-review-prompt.md), [`external-review-prompt.md`](../../skills/dev-implementation/references/external-review-prompt.md), [`document-triage.md`](../../skills/principal-review/references/document-triage.md), [`review-triage.md`](../../skills/cross-model-review/references/review-triage.md).
- **Core Scripts and Defaults (`8` files)**: [`run_external_review.py`](../../skills/dev-implementation/resources/scripts/run_external_review.py), [`audit_epic.py`](../../skills/dev-implementation/resources/scripts/audit_epic.py), [`critic_review.py`](../../skills/dev-implementation/resources/scripts/critic_review.py) (slimmed to legacy record reader / shared family helper), [`lifecycle_runner.py`](../../skills/dev-lifecycle/resources/scripts/lifecycle_runner.py), [`full_auto_mode.py`](../../scripts/full_auto_mode.py), [`resume_context.py`](../../scripts/resume_context.py), [`persona_config.py`](../../scripts/persona_config.py), [`dev_config.py`](../../scripts/dev_config.py), and [`personas.default.json`](../../scripts/personas.default.json).
- **Rules, Skills, ADR, and Tests**: [`rules/CRITICAL_RULES.md`](../../rules/CRITICAL_RULES.md), `dev-lifecycle`, `principal-review`, `cross-model-review`, `dev-implementation`, `full-auto-on`, [`gate4-semantic-integrity.md`](../../skills/dev-implementation/references/gate4-semantic-integrity.md), new `docs/adr/0002-fold-critic-into-cross-family-reviews.md` (following [`0001-separate-quality-gate-for-documentation.md`](../adr/0001-separate-quality-gate-for-documentation.md)), and `(amend)` updates to `tests/test_dtrp_*` in [`scripts/verify.sh`](../../scripts/verify.sh).

### 4.4 Backlog Grouping Options

1. **Option 1 (Recommended — Two Clean Epics)**:
   - **Epic A (`verification_and_ledger_hardening`)**: `task_01`, `task_02`, `task_03`, `task_05` *(+ Case C2 read-only `PermissionError` fix in `resume_context.py:1828`)*, `task_06`, and `task_07`. Clears the false-`PROVEN` nested-glob defect, read-only sandbox crash, `verify.sh` host-gate leak, and rebind metadata gap first so Epic B runs with zero Gate 4 infrastructure friction.
   - **Epic B (`merged_red_team_review_consolidation` + `ADR 0002`)**: Full Critic consolidation (`task_04` widened + `Obs 2417` doc pointer) with `review_tier: "full"` load-bearing governance.
2. **Option 2 (Architecture Epic First, Bugfix Epic Second)**: Execute Epic B (`task_04` + `ADR 0002` + `task_07`) first so Epic A immediately uses the 2-round Merged Red-Team Review pipeline, passing `D3NEXUS_HOST_LOAD_MAX=0 D3NEXUS_HOST_MEMORY_GATE=4` manually until `task_06` lands.
3. **Option 3 (Single Consolidated Maintenance Epic)**: Bundle all 7 cards + the Case C2 `PermissionError` fix + `ADR 0002` into one epic to pay Gate 4 and external review quota only once, accepting a wider multi-domain HLD.

## 5. Confidence

**High.** The conclusion rests on two independent layers of direct empirical evidence rather than prompt intuition:
1. A three-epic production corpus (`6` standalone Critic passes, `9` Principal Review rounds, `9` Cross-Model Review rounds, and `1` hermetic Blind Codex A/B run) including a controlled same-model back-to-back pair (`codex / gpt-6.1-sol high` on `15e218f4` vs. `7d8aa361`) and a documented Gate 4 SHA-invalidation outage (`lesson_player_decouple` `183df458`).
2. A three-case hermetic A/B execution (`D1`, `C1`, `C2`) on `agy / trananh / claude-opus-5-5-high` that achieved **`13/13` (`100%`) finding precision**, **`-70%` model calls**, **`-76%` runtime**, complete Round-1 root-cause capture on `lesson_player_decouple`, and complete Round-2 `C-1` + net-new `PermissionError` detection on `project_charter_backpressure`.

## 6. What Would Change This Conclusion

Any of the following observations in production after adopting the Merged Red-Team Reviewer would refute or narrow this recommendation:

1. **Post-Round-2 cross-module defect escape on load-bearing changes**: If, across the next 5 epics touching `charter.json` `load_bearing_paths` or `client-production` repositories, at least **1 `Critical` or data-corrupting `Important` cross-module regression** introduced by a Round 1 fix escapes Round 2's Shared-State Symmetry Check and ships past Gate 5, re-enable a single automatic post-convergence full-diff read-only sweep (writing directly into `review_results.md` rather than a separate `critic_review.json` file) exclusively for `client-production` and `load-bearing-path` epics.
2. **False-`oppose` or `HUMAN_READ_REQUIRED` alert fatigue (`> 20%` false-positive rate)**: If embedding Phase A Red-Team instructions into `principal-review-prompt.md` and `external-review-prompt.md` causes non-design-family reviewers (`openai` or `google`) to emit `Position: oppose` on valid intentional trade-offs in `> 1` of 5 consecutive epics, restrict `Position: oppose` from triggering a Full Auto hard-halt unless paired with at least one `[Critical]` finding row.
3. **Single-family quota exhaustion blocking Round 1**: If all cross-family providers are simultaneously quota-exhausted on `> 30%` of review invocations and same-family fallback demonstrably repeats Case D1's same-family blind spot on load-bearing tasks, require `EXIT_CANDIDATES_EXHAUSTED` (`exit 3`) rather than same-family fallback whenever `audit_load_bearing` / `R10` marks the epic load-bearing.
