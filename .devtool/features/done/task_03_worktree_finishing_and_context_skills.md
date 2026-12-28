---
id: "task_03_worktree_finishing_and_context_skills"
status: "done"
priority: "high"
assignee: null
epic: "obs_batch2_docs_hygiene"
dueDate: null
created: "2026-12-28T11:36:00+07:00"
modified: "2026-12-28T05:29:00Z"
completedAt: "2026-12-28T05:29:00Z"
labels: ["docs", "skills", "worktree", "finishing"]
order: "a03"
review_tier: "full"
depends_on: ["task_01_ui_and_test_lessons_reference"]
---

# Task 03: Worktree, Finishing, Context, Tasks, and Contract Skills

## Epic Reference

- **Epic**: [obs_batch2_docs_hygiene](../../epic/obs_batch2_docs_hygiene/obs_batch2_docs_hygiene.md)
- **Source Spec**: [2026-12-28-obs-batch2-docs-hygiene-design.md](../../epic/obs_batch2_docs_hygiene/2026-12-28-obs-batch2-docs-hygiene-design.md)
- **BDD Suite**: [bdd_scenarios.md](../../epic/obs_batch2_docs_hygiene/bdd_scenarios.md)

## Requirement Analysis

Apply Group A updates across `using-git-worktrees`, `finishing-a-development-branch`, `save-context`, `check-tasks`, and `sync-shared-contracts`, fix the stale `#commit-message-format` anchor in `finishing-a-development-branch/SKILL.md:239` (`#2617`), and add single-line load-triggered pointers to `../dev-implementation/references/ui-and-test-lessons.md` (`using-git-worktrees`, `sync-shared-contracts`).

## Files

Allowed files:
- `skills/using-git-worktrees/SKILL.md`
- `skills/finishing-a-development-branch/SKILL.md`
- `skills/save-context/SKILL.md`
- `skills/check-tasks/SKILL.md`
- `skills/sync-shared-contracts/SKILL.md`
- `tests/test_tto_docs_and_slimming.py` (amend) — line 240 `#2617` stale commit-format anchor assertion updated in the same commit as `finishing-a-development-branch/SKILL.md:239` so Wave 2 never breaks `verify.sh`

Read-only context:
- `skills/dev-implementation/references/ui-and-test-lessons.md` (new)
- `skills/sync-shared-contracts/resources/scripts/sync_contracts.py`
- `rules/CRITICAL_RULES.md`

## Design Rationale & Applicable Skills

- **Applicable Skills**: `task-observer` (`references/skill-authoring.md`), `doc_quality_check`, `verification-before-completion`.
- Disjoint from `task_02` so Wave 2 runs both tasks in parallel.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `tests/test_tto_docs_and_slimming.py` (`test_tto_st_05_pre_finish_bilingual_sync_hook`, L224-L241).
  - `skills/using-git-worktrees/SKILL.md`: Step 1a native worktree tools (L51-L60) and Step 2 setup/bootstrap notes.
  - `skills/finishing-a-development-branch/SKILL.md`: `verify-tier` table (L203-L220), Option 1 after `land` + anchor (L221-L270), Step 4 & Step 6 cleanup (L290-L380).
  - `skills/save-context/SKILL.md`: Section 6 (`--gate` / `--check-gate`, L101-L119) + new session-close temp-folder checklist (`#2567`).
  - `skills/check-tasks/SKILL.md`: `## Merged, Not Closed` (L46-L50).
  - `skills/sync-shared-contracts/SKILL.md`: CLI Reference (`ack`, L90-L102) and references section.
- **Downstream Callers**: `tests/test_tto_docs_and_slimming.py` (amended in `task_05` for `#2617`), `tests/test_gfhs_end_to_end_acceptance.py`, `tests/test_fpg_governance_text.py`.
- **Cross-Platform Bridges**: None.

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | TIER-B | `python3 -c 'from pathlib import Path; f = Path("skills/finishing-a-development-branch/SKILL.md").read_text(); assert "#2-commit-message-format-universal-standard" in f and "#commit-message-format)" not in f; assert "prove-tests" in f and "--mark-gate4-complete" in f and "follow-up" in f and "own question" in f and "native exit tool" in f; print("FIN_OK")'` | exit 0; contains "FIN_OK" | — |
| V2 | TIER-B | `python3 -c 'from pathlib import Path; checks = {"skills/using-git-worktrees/SKILL.md": ("git rev-list --count", "worktree.baseRef", "../dev-implementation/references/ui-and-test-lessons.md"), "skills/save-context/SKILL.md": ("linked worktree", "GATE_LEDGER.md", "temporary"), "skills/check-tasks/SKILL.md": ("separate", "remaining"), "skills/sync-shared-contracts/SKILL.md": ("WATERMARK_PINNING_TESTS_DETECTED", "--fail-on-pinned-tests", "../dev-implementation/references/ui-and-test-lessons.md")}; [(_ for _ in ()).throw(AssertionError((p, s))) for p, ss in checks.items() for s in ss if s not in Path(p).read_text()]; print("T03_OK")'` | exit 0; contains "T03_OK" | — |
| V3 | TIER-B | `python3 -c 'import re; from pathlib import Path; [(_ for _ in ()).throw(AssertionError((p, l))) for p in ("skills/using-git-worktrees/SKILL.md","skills/sync-shared-contracts/SKILL.md") for l in re.findall(r"\]\((\.\./dev-implementation/references/ui-and-test-lessons\.md[^)]*)\)", Path(p).read_text()) if not (Path(p).parent / l.split("#")[0]).is_file()]; print("T03_LINKS_OK")' && ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/web-quality-check/resources/scripts/run_safe_node_test.py skills/web-quality-check/resources/scripts/check_test_memory_hygiene.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py` | exit 0; contains "T03_LINKS_OK" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short tests/test_tto_docs_and_slimming.py tests/test_gfhs_end_to_end_acceptance.py tests/test_fpg_governance_text.py` | exit 0; contains "passed" | — |

RED: n/a — pure documentation edit across skill files with no runtime code change; V1–V3 verify anchor fix, content rules, and relative link resolution.

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done, Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **`skills/using-git-worktrees/SKILL.md`**:
  - `#2477`: In Step 1a, run `git rev-list --count origin/<base>..<base>` before delegating branch creation to a native worktree tool; when unpushed local commits are needed, run `git worktree add` from the local ref and enter via the native tool's existing-path mode (noting `worktree.baseRef` as alternative).
  - `#2583`: Note that worktrees entered via a native tool must exit through that same native tool (do not `cd` out for `git -C` removal).
  - `#2556`: Add one single line pointing to `../dev-implementation/references/ui-and-test-lessons.md#optional-native-library-in-device-builds` (load when bootstrapping mobile/native builds with untracked optional libraries).
- **`skills/finishing-a-development-branch/SKILL.md`**:
  - `#2617`: Change line 239 link anchor from `../../rules/CRITICAL_RULES.md#commit-message-format` to `../../rules/CRITICAL_RULES.md#2-commit-message-format-universal-standard`.
  - `#2588`: In the `verify-tier` table, note that any code-tree change since Gate 4 (including via base merge) invalidates `negative_proof.json` and requires `d3nexus prove-tests`, `audit_epic.py --require-proof`, traceability, epic quality run, and `--mark-gate4-complete` in that order inside one verifier brief.
  - `#2583`: In Option 1 / Step 4 / Step 6, add the native-worktree-isolated branch: do not `cd` out or run `git -C "$MAIN_ROOT"`; leave via the native exit tool (literal `"leave via the native exit tool"`) and bundle removal consent into the Option 1 merge question.
  - `#2565`: After merge, scan the epic folder for follow-up files, count items no card names, offer to write cards (one per visible-effect item, one grouping the rest), and report the uncarded count if declined.
  - `#2591`: Ask whether work is finished as its own question after listing remaining open items, never bundled into a commit or ledger prompt.
  - Preserve all tokens asserted by `tests/test_tto_docs_and_slimming.py` (`### Pre-Finish Hook: Epic Archival & Kanban Clean-up`, `sync_task_status.py`, `archive-done`, `resume_context.py`, `--complete`) and `tests/test_gfhs_end_to_end_acceptance.py` (`noop` receipt reuse prose; no unconditional `Test All`).
- **`skills/save-context/SKILL.md`**:
  - `#2536`: In section 6, note that `--gate` run from a linked worktree writes `.devtool/GATE_LEDGER.md` inside that worktree (rows left in the primary checkout collide at merge).
  - `#2567` (merged into `#2565`): Add the 4-item session-close checklist before deleting a temporary folder (move reusable scripts without home paths onto cards, save agent handoff prompts onto cards, run contract check and assign cards/reasons, write one pickup index before deleting).
- **`skills/check-tasks/SKILL.md`**:
  - `#2591`: Under `## Merged, Not Closed`, state that marking an entry done must be asked as a separate question after listing remaining open work, never bundled with a ledger commit.
- **`tests/test_tto_docs_and_slimming.py` (line 240, `#2617`)**:
  - Replace only `"../../rules/CRITICAL_RULES.md#commit-message-format"` with `"../../rules/CRITICAL_RULES.md#2-commit-message-format-universal-standard"` in the same commit as `finishing-a-development-branch/SKILL.md:239`. Do NOT alter any byte/word cap assertion.
- **`skills/sync-shared-contracts/SKILL.md`**:
  - `#2532`: Under CLI Reference `ack`, document `WARNING: WATERMARK_PINNING_TESTS_DETECTED` and `--fail-on-pinned-tests` (cross-referencing `worker-execution-rules.md` against hardcoded `sha256:` test literals).
  - `#2605`: Add one single line pointing to `../dev-implementation/references/ui-and-test-lessons.md#fake-server-wire-value-rejection` (load when acknowledging contracts or writing fake servers for journey tests).

## Definition of Done

- [x] `finishing-a-development-branch/SKILL.md` fixes `#2617` anchor alongside `tests/test_tto_docs_and_slimming.py:240` and adds `#2565`, `#2583`, `#2588`, `#2591` without dropping pinned GFHS/TTO tokens (V1, V4) — V1 exit 0 FIN_OK; V4 exit 0, passed
- [x] `using-git-worktrees`, `save-context`, `check-tasks`, and `sync-shared-contracts` carry all required updates and exact relative pointers (V2, V3) — V2 exit 0 T03_OK; V3 exit 0 T03_LINKS_OK
- [x] All changes stay within `Allowed files` with no `*.vi.md` or profile-name exposure (V1, V2, V3, V4) — SCOPE PASS, 6 changed paths in scope; V1-V4 exit 0
- [ ] Human review of Batch 2 doc hygiene completes (Gate 5)

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/obs_batch2_docs_hygiene/task_01_ui_and_test_lessons_reference.md)
