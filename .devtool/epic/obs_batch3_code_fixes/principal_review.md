# Principal Review: obs_batch3_code_fixes

## Round 1

- **Date**: 2026-12-29T01:41:37Z
- **SHA**: abcdb49acea680ed1d49ffc8fece3661682fca42
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Sandbox**: provider limits
- **Secrets**: none copied
- **Kind**: principal
- **Position**: concerns
- **Strongest-Objection**: The prescribed hold-back procedure can destroy staged content while its byte-restoration check reports success.
- **Raw log**: `build/reviews/obs_batch3_code_fixes_principal_round1_abcdb49.raw.log`

### Red-Team Top-3 Risks

1. Hold-back loses index state or leaves files removed after process termination.
2. auth_expired bypasses lifecycle stop handling and conflicts with an immutable regression assertion.
3. Scoped sys.path cleanup still permits cached modules from another worktree.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/obs_batch3_code_fixes/task_05_red_holdback_condition5_brief_and_sweep.md:71 | Decisions Already Made: `git checkout HEAD -- <p>` rewrites both index and worktree, but the backup preserves only worktree bytes. With HEAD=A, index=B, worktree=C, restoration loses B while SHA-256(C) passes. Proposed: replace only worktree content, preserve index entries and file metadata, and extend OB3-EC-04 to verify partially staged files and staged additions. | fixed in c70f4754 |
| 2 | Important | .devtool/epic/obs_batch3_code_fixes/obs_batch3_code_fixes.md:88 | Least-Confident Decisions / LCD-3: `finally` does not establish interruption recovery. The read-only SIGTERM probe exited −15 without executing `finally`; OB3-EC-04 covers failures/exceptions, not this case. TemporaryDirectory cleanup also needs a policy for restoration failure. Proposed: specify recoverable backups and a recovery manifest, retain them until every restoration succeeds, and add termination and partial-restoration failure tests. | fixed in c70f4754 |
| 3 | Important | .devtool/epic/obs_batch3_code_fixes/task_03_dispatch_auth_expired_and_auto_memory.md:34 | Impact Analysis & Blast Radius: the status migration omits its lifecycle consumer. `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:2397` recognizes only `model_unavailable` and `preflight_failed`; probes confirmed `auth_expired` misses both pooled and direct stop branches. Additionally, `tests/test_fpg_agy_dispatch.py:657` explicitly requires the old authentication status, but is read-only and omitted from V4. Proposed: assign runner propagation to Task 04, order it after Task 03, authorize the narrow test amendment, and verify checkpoint/pending-decision behavior end to end. | fixed in c70f4754 |
| 4 | Important | .devtool/epic/obs_batch3_code_fixes/task_03_dispatch_auth_expired_and_auto_memory.md:62 | Decisions Already Made: adding the memory variable to defaults does not guarantee `"1"`. `scripts/agy_dispatch.py:110` preserves any nonblank inherited value; the proposed-defaults probe retained `"0"`. Proposed: explicitly force `"1"` for headless Claude launches and test inherited `"0"` with the pager guard both enabled and disabled. | fixed in c70f4754 |
| 5 | Important | .devtool/epic/obs_batch3_code_fixes/task_01_profile_masking_exposure_and_rebind.md:59 | Decisions Already Made: masking only `output_tail` leaves the approved shared-log requirement unowned. The spec requires dispatch-log masking at `2026-12-28-obs-batch3-code-fixes-design.md:64`; `scripts/agy_dispatch.py:366` writes chunks unchanged, and lines 352 and 384 persist profile labels. The in-memory writer probe retained the synthetic profile. Proposed: enumerate the serialized sinks, assign their redaction to Task 03, and test persisted logs as well as evidence tails. | fixed in c70f4754 |
| 6 | Important | .devtool/epic/obs_batch3_code_fixes/task_01_profile_masking_exposure_and_rebind.md:32 | Requirement Analysis: excluding `+++` by prefix can skip actual added content. A source line `++ ob3_profile` appears in a unified hunk as `+++ ob3_profile`, so the prescribed exclusion can suppress a new E3 hit. Proposed: distinguish file headers from additions using hunk state and add this case to OB3-EC-01 for both staged and branch diffs. | fixed in c70f4754 |
| 7 | Important | .devtool/epic/obs_batch3_code_fixes/task_05_red_holdback_condition5_brief_and_sweep.md:70 | Decisions Already Made: endpoint `git diff red_head..verify_head` cannot establish that every intervening commit avoided Allowed files; a modification followed by a revert disappears. The existing implementation inspects commits individually at `skills/dev-implementation/resources/scripts/task_contract.py:1541`. Proposed: union paths from every intervening commit, retain the linear-history bound, and add a modify-then-revert rejection test. | fixed in c70f4754 |
| 8 | Important | .devtool/epic/obs_batch3_code_fixes/task_05_red_holdback_condition5_brief_and_sweep.md:73 | Decisions Already Made: removing temporary search paths does not prevent reuse of cached foreign modules. `evals/claim-evidence-rules/run_scenarios.py:559` imports by global module name; the probe reused worktree A’s cached module after switching to worktree B. The approved audit also names callers excluded from Allowed files, including `prove_epic_tests.py:37` and `sync_task_status.py:47`. Proposed: specify origin-aware module loading/cache ownership, assign the omitted callers, and assert both path cleanup and module origins across two worktrees. | fixed in c70f4754 |
| 9 | Important | .devtool/epic/obs_batch3_code_fixes/task_05_red_holdback_condition5_brief_and_sweep.md:44 | Impact Analysis & Blast Radius: the cited resume-context “JSON block extractor” is actually `_parse_gate_ledger_jsonl_text` at `scripts/resume_context.py:621`, which splits input into lines before decoding. Adding `strict=False` there cannot recover multiline plans. The actual fenced extractor is `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:623`. Proposed: remove the erroneous ledger-parser change from the spec/task and give Task 04 an explicit raw-newline plan-recovery test. | fixed in c70f4754 |
| 10 | Important | .devtool/epic/obs_batch3_code_fixes/task_05_red_holdback_condition5_brief_and_sweep.md:72 | Decisions Already Made: subject-based exclusions do not reuse the existing commit-ownership contract and can hide product fixes titled as audit/bookkeeping. Existing ownership comes from evidence paths at `skills/dev-implementation/resources/scripts/audit_epic.py:685`, with outside commits selected at line 715. Proposed: reuse that evidence-based classification and test misleading subjects with production changes. | fixed in c70f4754 |
| 11 | Important | .devtool/epic/obs_batch3_code_fixes/task_04_companion_contracts_backpressure_and_runner_quota.md:67 | Decisions Already Made: any active Gate 5 row qualifies, whereas the approved spec requires merge/landed approval. Gate approval text is stored without such qualification at `scripts/resume_context.py:2026`. The `>=` comparison also permits an earlier Gate 5 tied with a subsequent Gate 4 timestamp. Proposed: require merge/landed semantics and unambiguous ordering after the latest Gate 4; add non-landing, revoked, and timestamp-tie cases. | fixed in c70f4754 |
| 12 | Important | .devtool/epic/obs_batch3_code_fixes/task_02_external_review_delta_needs_sandbox_and_dirty.md:31 | Requirement Analysis: skipping only MEASURE still demands variables belonging exclusively to other unexecuted task rows. The patched-function probe retained `RED_ONLY`; pre-check execution runs HLD integration commands at `skills/dev-implementation/resources/scripts/run_external_review.py:3033`. Proposed: define and enforce the mapping between executed commands and required task Needs, with a regression showing an unrelated RED-only variable does not block review. | fixed in c70f4754 |
| 13 | Important | .devtool/epic/obs_batch3_code_fixes/task_02_external_review_delta_needs_sandbox_and_dirty.md:66 | Decisions Already Made: the preload filter omits Node’s `--experimental-loader` alias. A read-only runtime probe accepted that option and attempted module loading, so the enumerated filter leaves the sandbox preload failure reachable. Proposed: normalize and remove supported loader aliases, testing separate/equals forms while preserving safe flags. | fixed in c70f4754 |

Raw output:

```text
Position: concerns
Strongest-Objection: The prescribed hold-back procedure can destroy staged content while its byte-restoration check reports success.
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-29T01:47:40Z
- **SHA**: 5b0d4bab5247861e446aa1ff045c45e365b70113
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Sandbox**: provider limits
- **Secrets**: none copied
- **Kind**: principal
- **Scope**: delta from round 1 (abcdb49)
- **Position**: concerns
- **Strongest-Objection**: Round 1 finding #9 remains unresolved in Task 05’s completion contract.
- **Raw log**: `build/reviews/obs_batch3_code_fixes_principal_round2_5b0d4ba.raw.log`

### Red-Team Top-3 Risks

1. Task 05 cannot satisfy its Definition of Done without implementing JSON parsing in the wrong module.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/obs_batch3_code_fixes/task_05_red_holdback_condition5_brief_and_sweep.md:130 | [INCOMPLETE_FIX] Definition of Done still requires `resume_context.py` to parse subagent JSON, although revised line 33 assigns that responsibility exclusively to Task 04. Source confirms `scripts/resume_context.py:621` parses ledger JSONL; the fenced extractor is `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:623`. Proposed: remove the JSON-parsing clause from Task 05’s DoD, retaining its standing-questions requirement and Task 04’s extractor obligation. | fixed in 4cc54b98 |

Raw output:

```text
Position: concerns
Strongest-Objection: Round 1 finding #9 remains unresolved in Task 05’s completion contract.
Verdict: CHANGES REQUIRED
```
