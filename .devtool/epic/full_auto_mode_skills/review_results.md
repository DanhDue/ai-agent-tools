# Cross-Model Review: full_auto_mode_skills

## Round 1

- **Date**: 2026-12-07T20:48:35Z
- **SHA**: f69727266d9bca5bd5b7510146faeae7d3b7bae5
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Raw log**: `build/reviews/full_auto_mode_skills_code_round1_f697272.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | scripts/resume_context.py:1840 | Gate 1 accepts an HLD overview as its spec; target `audio` also accepts an `audio-player` spec. Both reproduced. Proposed: resolve an explicitly bound spec and reject overview files and substring-only matches. | fixed in eca4b034 |
| 2 | Important | skills/dev-implementation/resources/scripts/sync_task_status.py:1587 | Prerequisite certification accepts `refs/heads/main` and detached checkouts because the guard rejects only another epic’s branch. A main checkout certified successfully in the probe. Proposed: require membership in the expected prerequisite branch refs and certify that branch’s HEAD. | fixed in eca4b034 |
| 3 | Important | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:5450 | Armed status is cached across external review. Disarming during review still permits subsequent arbiter dispatch, ledger append, and automatic code fixing; reproduced through the production arbiter path. Principal Review has the same pattern. Proposed: recheck TTL and authorization after dispatch returns and before arbitration or fixes. | fixed in eca4b034 |
| 4 | Important | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:1174 | Completion checks raw armed membership without enforcing TTL. An expired target was completed and disarmed as `gate5_reached`, bypassing `TTL_EXPIRED` cleanup. Proposed: enforce TTL before every completion transition. | fixed in eca4b034 |
| 5 | Important | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:1660 | Exceptions from `_run_stages` bypass `_ensure_armed_failure_disarmed`. An injected startup `OSError` escaped with zero cleanup calls, leaving authorization armed. Proposed: perform scoped cleanup on exceptional exits, including queue initialization failures, before propagating the error. | fixed in eca4b034 |
| 6 | Important | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:5443 | Resuming after the Round 3 fix resets the effective limit to three while the persisted round is already three. The granted Round 4 verification is skipped and execution immediately hard-halts. Proposed: restore the pending extra-round phase from durable state for both review kinds. | fixed in eca4b034 |
| 7 | Important | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:6400 | Queue `--dry-run` executes worktree creation; dependency resolution can also create integration branches and merge commits. The worktree command was reproduced with subprocess execution intercepted. Proposed: produce the dry-run plan before Git mutations and avoid successful-completion reporting. | fixed in eca4b034 |
| 8 | Important | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:6507 | With targets `[alpha, beta]`, running `--epics alpha` returns success and announces auto-disarm while `beta` remains unfinished and authorization remains armed. Reproduced using production completion logic. Proposed: validate coverage of remaining targets and verify actual completion/disarm before emitting Unified Gate 5 readiness. | fixed in eca4b034 |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-07T21:30:06Z
- **SHA**: bf0e6b2d94e1ba42057cd3932b66472da8d4fb7d
- **Base**: main
- **CLI**: kiro
- **Profile**: default
- **Model**: claude-opus-5.5
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Raw log**: `build/reviews/full_auto_mode_skills_code_round2_bf0e6b2.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:step_cross_model_review/step_principal_review (armed `if cb:` branches) | armed branches rely on `evaluate_circuit_breakers`, whose `round_num >= max_rounds and "Critical" in content` fallback always matches the static `\| Critical \|` Round Comparison header in real triage output; armed Round 3 always uses the extra pass and Round 4 always hard-halts `PIVOT_EXHAUSTED_FIX_LOOP` with zero Critical findings, and the success tests pass only on made-up triage text. Proposed: in armed mode, decide the circuit breaker from the parsed `- **Action**:` line (`CIRCUIT_BREAKER_HALT (...)`) and Critical row counts from `_extract_cross_model_findings`, not the substring fallback; rebuild the Round 3/4 test fixtures from real `run_external_review.py triage` output, including the Round Comparison table. | fixed in 13831d3 |
| 2 | Important | rules/CRITICAL_RULES.md:Rule 1 and Rule 3 | unrelated mandatory rules were weakened to fit the byte cap ("workflow/skill … fix all issues" became "skill … fix issues"; "STRICTLY PROHIBITED without explicit permission" became "PROHIBITED without permission"), beyond the narrow armed exception. Proposed: restore the original Rule 1 and Rule 3 wording (8064 + about 31 bytes stays under 8192) and keep edits limited to the armed-exception clauses. | fixed in 13831d3 |
| 3 | Minor | scripts/full_auto_mode.py:_TRAILING_SPAN_RE/_split_location_and_anchor | `path:L142`, `path (line 142)` and `path, line 142` keep the line number in the pivot key, so a line-shifted repeat fix loop avoids the +1 cap. Proposed: strip `:L?\d+(?:[-:]L?\d+)*$` and trailing `(line N)` / `, line N` spans. | fixed in 13831d3 |
| 4 | Minor | scripts/full_auto_mode.py:arm_full_auto | re-arming (the TTL renewal path the halt message recommends) resets `completed_epics`, `pivot_counts` and `arbiter_extra_round_used`, restarting the +1 caps. Proposed: when re-arming the same targets, keep the caps and completed epics and refresh only `expires_at`. | fixed in 13831d3 |
| 5 | Minor | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:run_full_auto_queue (`queue_base = cfg.base_branch or raw_state...`) | `--base` defaults to `main`, so the armed `base_branch` is never used, while the partial-recovery report names the armed base. Proposed: prefer the armed `base_branch` unless `--base` is given explicitly. | fixed in 13831d3 |
| 6 | Minor | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:_draft_fix_plan (armed `plan_file`/commit title) | armed Principal Review and Gate 4 plans overwrite the Cross-Model Review `fix_plan_round<N>.md` under a "Cross-Model Review" commit title, and `_has_pending_arbiter_extra_round("code")` can count a principal Round 3 plan as code-review evidence. Proposed: name the file per stage (for example `principal_fix_plan_round<N>.md`) and use a stage-correct commit title. | fixed in 13831d3 |
| 7 | Minor | scripts/full_auto_mode.py:record_pivot_attempt | `pivot_counts` is keyed only by `file::symbol`, shared across queued epics, so a stacked child hitting a fix loop on a symbol its parent already pivoted on is exhausted on its first occurrence. Proposed: key pivot counts by `<epic_slug>\|<pivot_key>`. | dismissed: Frozen Tier-1 Spec §2.1 (L148-L150), §3.3 (L267), and HLD §Module Contracts item 1 (L108) explicitly lock record_pivot_attempt(root, pivot_key) and queue-wide pivot_counts['<rel_path>::<discriminator>'] = 1 (asserted in FAM-HP-04 test_fam_end_to_end_acceptance.py:762 and test_fam_runner_arbiter.py:587). |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

## Round 3

- **Date**: 2026-12-07T22:19:27Z
- **SHA**: 3263397717bd9efb76ce5d293c67495b0f85345f
- **Base**: main
- **CLI**: kiro
- **Profile**: default
- **Model**: claude-opus-5.5
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Raw log**: `build/reviews/full_auto_mode_skills_code_round3_3263397.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | rules/CRITICAL_RULES.md:L38-L42,L49-L51 | The 8192-byte cap was met by deleting existing rule wording outside the narrow armed exception the HLD allows: "pausing only on", "no Review Choice prompt", "unified … (never double-prompt)", the AUTO MODE scope "(Gate 2 `Triển khai (tự động)` or runner)", "the same check failing twice" and "stop for Role 1.0". Proposed: restore the original wording of Rules 5.1–5.3 and the Section 6 AUTO MODE bullet. Recover the bytes by dropping the duplicate parenthetical "(unless `d3nexus:full-auto-on` is armed: Role 2.1 Arbiter stamps Gates 1–2 to Gate 5)" from 5.1, since the Section 6 halt-criteria sentence already states the armed exception, or by moving that detail into skills/full-auto-on/SKILL.md. | fixed in 2884979 |
| 2 | Minor | scripts/full_auto_mode.py:_strip_trailing_line_spans | `src/a.py:142 (reduce_queue)`, `src/a.py:142-150, 160` and `src/a.py lines 10-20` keep line numbers in the pivot key (probed), so a line-shifted repeat can slip past the +1 pivot cap. Proposed: strip a `:\d+` span that is followed by a parenthetical, comma-separated line lists, and bare `lines N-M` suffixes. | fixed in 2884979 |
| 3 | Minor | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:_parse_finding_rows/_extract_review_findings/_fix_plan_artifact_for_stage | Some changes also run when Full Auto is off: "deferred" now counts as closed, 7-column triage rows get an Open/Deferred status, non-finding sections are skipped, and Gate 4 plans are renamed to `fix_plan_round<N>_gate4.md` with a new commit title. The HLD promises disarmed code paths "100% identical to v1.42.0", and check-tasks `tasks_server.py:1461` only looks for `fix_plan_round{N}.md`, so the check-tasks UI no longer shows principal and Gate 4 plans. Proposed: limit the renaming and status changes to armed runs, or record them as intended baseline fixes and teach `tasks_server.py` the `_principal`/`_gate4` suffixes. | fixed in 2884979 |
| 4 | Minor | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:_hard_halt_full_auto callers | `criteria[0]` from the Arbiter is used as the halt code and saved as `disarmed_reason`, so codes outside the five-code Safety Floor (for example `SHARED_CONTRACT_CONFLICT`, `UNPARSEABLE`, `INVALID_ARBITER_PAYLOAD`) reach Role 1.0. Proposed: map unknown criteria to `TIER1_CRITICAL_CONFLICT` and keep the raw criteria in the decision text. | fixed in 2884979 |
| 5 | Minor | scripts/full_auto_mode.py:complete_epic | It never checks whether Full Auto is still armed. A `complete-epic` call after a `TTL_EXPIRED` or hard-halt disarm that finishes the target set overwrites the halt reason with `gate5_reached`. Proposed: refuse to complete, or keep the existing `disarmed_reason`, when `armed is not True`. | fixed in 2884979 |
| 6 | Minor | skills/full-auto-off/SKILL.md:Immediate Effects | It says `lifecycle_runner.py` immediately restores interactive pauses. In fact a disarm during a run halts the runner with `FULL_AUTO_DISARMED`. The spec also says `off` prints the recorded decisions, but the skill makes that optional. Proposed: say that a disarm mid-run stops the runner cleanly and baseline pauses apply on the next run, and run `render-report` as part of the disarm. | fixed in 2884979 |

Raw output:

```text
Verdict: CHANGES REQUIRED
```
