# Principal Review: observation_closure_loop

## Round 1

- **Date**: 2026-12-23T11:19:46Z
- **SHA**: 673ee1684ea9f02759caaa5f118df9e3751802ff
- **Base**: main
- **CLI**: agy
- **Profile**: lixitet01
- **Model**: gemini-4-carbon-medium
- **Thinking**: medium
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: google
- **Skipped**: 13 agy pool profiles (1 auth needed, 12 disabled)
- **Kind**: principal
- **Position**: concerns
- **Strongest-Objection**: Task 04's placement of `OBSERVATIONS_ADDRESSED:` directly after `self._human_read_line()` in `render_final_executive_report` breaks four pinned report-layout tests in `V5` outside `Allowed files`, and Task 02's `obs-close-epic` omits duplicate-ID and frontmatter pre-validation before mutating the git-ignored log.
- **Raw log**: `build/reviews/observation_closure_loop_principal_round1_673ee16.raw.log`

### Red-Team Top-3 Risks

1. `lifecycle_runner.py:render_final_executive_report` inserting `self._observations_addressed_line()` immediately after `self._human_read_line()` fails `test_vint_reports_and_briefs_integration.py`, `test_dtrp_runner_critic_and_reports_integration.py`, `test_pcb_runner_integration.py`, and `test_pcb_e2e_acceptance.py` in Task 04 `V5`.
2. `obs-close-epic` Steps 8–11 only pre-check `observation_state == "missing"`, allowing irreversible partial archival in git-ignored `observation-log/` when a later row fails frontmatter/duplicate-ID validation or corrupting collided files on `partial` status notes.
3. `weekly-review.md:121-122` retains "Archive observation files resolved in *previous* sessions (see Archival on Write in SKILL.md)" while Task 05 drops Spec Unit 2's hand-edit repair sweep from `observation-log.md` and `how-to-log.md`.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/observation_closure_loop/task_04_readiness_audit_and_gate5_line.md:## Decisions Already Made (and .devtool/epic/observation_closure_loop/observation_closure_loop.md:## Module Contracts and Interfaces, item 7) | Placing `self._observations_addressed_line()` directly after `self._human_read_line(),` in `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:8028-8036` (`render_final_executive_report`) breaks four existing positional assertions in Task 04 `V5` (`tests/test_vint_reports_and_briefs_integration.py:140-144` `lines[1:4]`, `tests/test_dtrp_runner_critic_and_reports_integration.py:98-99` `lines[flag + 1 : flag + 3]`, `tests/test_pcb_runner_integration.py:173-179` `after_flag[:3]`, and `tests/test_pcb_e2e_acceptance.py:144-148` `report_lines[flag_idx + 1 : flag_idx + 3]`), none of which are in `Allowed files`. Proposed: Update Task 04 (`## Decisions Already Made`, `lifecycle_runner.py` bullet, and `skills/dev-implementation/SKILL.md:309` bullet) and `observation_closure_loop.md` (item 7) so `render_final_executive_report` places `self._observations_addressed_line(), ""` after `*_critic_gate5_block(self.root, self.epic_slug, self.config.base_branch), ""` (directly before `"## Review Lifecycle Summary"`), and `skills/dev-implementation/SKILL.md:309` lists `OBSERVATIONS_ADDRESSED:` after `review-report` and the non-review reason sentences rather than between `HUMAN_READ_REQUIRED:` and `review-report`. | fixed in f6fabc44 |
| 2 | Important | .devtool/epic/observation_closure_loop/task_02_observations_addressed_table_and_obs_close_epic.md:## Decisions Already Made (CLI `close-epic` Steps 8, 10, 11) | Spec Unit 1 item 3 (`2026-12-23-observation-closure-loop-design.md:129`) and Task 02 Design Rationale (`L45`) require validating every row before mutating any file in the git-ignored log as `close_observations` does (`scripts/observation_log_tools.py:759-782`), but Step 8 checks only `observation_state == "missing"`, Step 10 invokes `close_observations` per `resolved` ID (archiving earlier rows irreversibly before a later row fails on shared duplicate IDs or missing YAML frontmatter), and Step 11 lacks duplicate-ID refusal (`len(active_matches) > 1`, `skills/task-observer/references/observation-log.md:289-291`) for `partial` notes. Proposed: Expand Step 8 of `close-epic` in Task 02 (`## Decisions Already Made`) to pre-validate all `resolved` and `partial` IDs before any file write—refusing `missing`, refusing `len(active_matches) > 1` (`observation id <id:04d> is shared by ...; renumber all but one`), and refusing active `resolved` files whose `FRONTMATTER_BLOCK_RE.match(...)` is `None`—and pass the single validated `Path` per active ID into Steps 10 and 11. | fixed in f6fabc44 |
| 3 | Important | .devtool/epic/observation_closure_loop/task_05_task_observer_references.md:## Impact Analysis & Blast Radius and ## Decisions Already Made | Spec Unit 2 (`2026-12-23-observation-closure-loop-design.md:148-151`) requires rewriting every grace-period passage under `skills/task-observer/references/` while retaining the "on every write, first move already-resolved files" sweep (without date comparison) as a repair step for hand-edited files, yet Task 05 drops that repair sweep from `observation-log.md:337-372` and `how-to-log.md:190-200` without a Spec Erratum and leaves `skills/task-observer/references/weekly-review.md:121-122` saying `Archive observation files resolved in *previous* sessions (see Archival on Write in SKILL.md)` (preserving grace-period wording and citing `SKILL.md:1-93`, where `Archival on Write` no longer lives). Proposed: In Task 05 (`## Impact Analysis & Blast Radius` and `## Decisions Already Made`), retain the date-free repair sweep sentence (`On every write, first move any already-resolved file that a hand edit left in observation-log/ to archive/.`) in `observation-log.md` (`## Archival`) and `how-to-log.md` (`## Archival on Write`), and rewrite `weekly-review.md:121-122` to move any already-resolved file left behind by a hand edit (`references/how-to-log.md`, Archival on Write) instead of referencing "resolved in *previous* sessions" or `SKILL.md`. | fixed in f6fabc44 |
| 4 | Minor | .devtool/epic/observation_closure_loop/task_06_lifecycle_wiring_section61_and_e2e_acceptance.md:## Decisions Already Made (`scripts/resume_context.py:4074-4085`) | `emit_handoff_prompt` (`scripts/resume_context.py:3998, 4027-4029, 4045`) binds `target_dir = epic_dir or epic_slug` for `<epic_dir>` CLI arguments, whereas Task 06 specifies `d3nexus obs-close-epic {epic_slug} --base <base_branch>`, which fails with exit `2` (`no HLD for epic ...`) when `--epic-dir` differs from `--epic`. Proposed: Change `{epic_slug}` to `{target_dir}` in the `d3nexus obs-close-epic {target_dir} --base <base_branch>` rule of `emit_handoff_prompt` (`mode == "finish"`). | fixed in f6fabc44 |
| 5 | Minor | .devtool/epic/observation_closure_loop/task_01_obs_close_status_and_parked_condition.md:## Decisions Already Made (`New contract (tests)`, and matching test contracts in Tasks 02–04, 06) | `_resolve_log_dir_with_source` (`scripts/observation_log_tools.py:119-127`) checks `D3NEXUS_OBS_LOG` before `D3NEXUS_OBS_DIR`, so subprocess tests that set `D3NEXUS_OBS_DIR` without clearing `D3NEXUS_OBS_LOG` from the inherited environment can still resolve a host log path when `D3NEXUS_OBS_LOG` is exported in the caller's shell. Proposed: Specify in the `New contract (tests)` bullets of Tasks 01–04 and 06 that subprocess environments clear `D3NEXUS_OBS_LOG` whenever isolating via `D3NEXUS_OBS_DIR`. | fixed in f6fabc44 |

Raw output:

```text
Position: concerns
Strongest-Objection: Task 04's placement of `OBSERVATIONS_ADDRESSED:` directly after `self._human_read_line()` in `render_final_executive_report` breaks four pinned report-layout tests in `V5` outside `Allowed files`, and Task 02's `obs-close-epic` omits duplicate-ID and frontmatter pre-validation before mutating the git-ignored log.
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-23T11:27:25Z
- **SHA**: f5002a7c57b5c62c0dbec2a653a5cba66d4d0dfb
- **Base**: main
- **CLI**: agy
- **Profile**: lixitet01
- **Model**: gemini-4-carbon-medium
- **Thinking**: medium
- **Status**: completed
- **Verdict**: PASS
- **Family**: google
- **Skipped**: 13 agy pool profiles (13 disabled)
- **Kind**: principal
- **Scope**: delta from round 1 (673ee16)
- **Position**: approve
- **Strongest-Objection**: none
- **Raw log**: `build/reviews/observation_closure_loop_principal_round2_f5002a7.raw.log`

### Red-Team Top-3 Risks

1. none

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|

Raw output:

```text
Position: approve
Strongest-Objection: none
Verdict: PASS
```
