---
id: "task_04_principal_autobase_disclaimer_guard_and_new_revision"
status: "done"
priority: "high"
assignee: null
epic: "external_review_isolation_and_failover"
dueDate: null
created: "2026-12-17T11:35:00+07:00"
modified: "2026-12-17T08:08:34Z"
completedAt: "2026-12-17T08:08:34Z"
labels: ["architecture", "contract", "feature"]
order: "a04"
review_tier: "full"
---

# Task 04: Implement Principal Auto-Base Derivation, Scope-Disclaimer PASS Guard, and --new-revision Epoch Archival

Epic: [external_review_isolation_and_failover](../../epic/external_review_isolation_and_failover/external_review_isolation_and_failover.md)

## Requirement Analysis

When an epic's Stage 1/2 artefacts are committed directly onto `main`, invoking `run_external_review.py run --kind principal --base main` resolves `base_sha == sha`, sending an empty diff that causes reviewers to emit scope-disclaiming `"Verdict: PASS"` replies which `classify_review_attempt()` records as `AUTO_PASS_CLEAN` (`Obs 2138, 2166`). Furthermore, when an epic undergoes a substantive redesign after 2 rounds, `MAX_REVIEW_ROUNDS = 2` blocks fresh Round 1 full reviews with no revision archival flag (`Obs 2306`; `LCD-2`). Implement `_derive_epic_parent_base()` in `run_principal()` (with graceful root-commit fallback), reject scope-disclaiming empty-diff `PASS` prose via `_SCOPE_DISCLAIMER_RE`, add `--new-revision` archiving existing rounds into a top-of-file `## Superseded Rounds` section using `### Revision <K> — Round <M>` (`K = max(existing_revs, default=0) + 1`), and update `rounds_in()` plus `lifecycle_runner.py` round scanners so active round slices close strictly on `_SYSTEM_LEVEL2_HEADING_RE` (`^##\s+Superseded\s+Rounds(?:\b|$)`).

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `skills/dev-implementation/resources/scripts/critic_review.py`
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `skills/check-tasks/resources/scripts/check_tasks.py`
- `tests/test_erif_scope_and_revision_integration.py` (new)

Read-only context:
- `.devtool/epic/external_review_isolation_and_failover/external_review_isolation_and_failover.md`
- `.devtool/epic/external_review_isolation_and_failover/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `skills/dev-implementation/resources/scripts/test_run_external_review.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Placing `## Superseded Rounds` immediately below the `# ...` H1 title and *above* active `## Round 1` with `### Revision <K> — Round <M>` (`K = max(existing_revs, default=0) + 1`, `LCD-2`), closing active slices strictly on `_SYSTEM_LEVEL2_HEADING_RE` (`^##\s+Superseded\s+Rounds(?:\b|$)`) in `rounds_in()`, `critic_review._parse_review_rounds()`, and `lifecycle_runner.py`, and stripping fenced code blocks before matching `^##\s+Round\s+(\d+)\b` in `lifecycle_runner._recorded_review_rounds()` and `check_tasks._parse_review_rounds_summary()` guarantees 100% consistency across all 4 consumers even when rounds contain `## Findings` subheadings or archived raw outputs quote `## Round 1`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/run_external_review.py` (`7548` lines): `rounds_in` (`L2224-L2239`), `classify_review_attempt` (`L2839-L2881`), `_completed_rounds_count` / `_warn_if_base_equals_head` / `run_principal` (`L4806-L4938`), `run` (`L5015-L5140`), and `main` CLI parser (`L7380-L7470`).
  - `skills/dev-implementation/resources/scripts/critic_review.py` (`829` lines): `_parse_review_rounds` (`L536-L565`).
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (`8185` lines): principal decision blocks inside `_apply_minor_fixes` (`L3211-L3235`) and `_apply_aligned_fixes` (`L3301-L3325`), code decision writer `_record_review_decisions` (`L5853-L5918`, including round heading check at `L5878-L5883`), and `_recorded_review_rounds` (`L6391-L6406`).
  - `skills/check-tasks/resources/scripts/check_tasks.py` (`7241` lines): `_parse_review_rounds_summary` (`L3720-L3762`).
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_run_external_review.py`, `tests/test_phase1a_review_and_streaming.py`, `tests/test_mrtr_prompts_and_symmetry_integration.py`, `tests/test_check_tasks_kanban_and_telemetry_fixes.py`, `tests/test_lifecycle_runner.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 95% line and branch coverage on `_derive_epic_parent_base`, `_SCOPE_DISCLAIMER_RE`, `archive_superseded_rounds`, and `rounds_in`.

### BDD SCENARIOS

Covers: ERIF-HP-05, ERIF-EC-04, ERIF-EC-05, ERIF-ST-03, ERIF-AR-03

```gherkin
Scenario: [ERIF-HP-05] [Tier C - Integration] Principal review auto-derives pre-epic parent base commit when --base equals HEAD
Given a temporary git repository where commit C0 initializes "README.md" on "main" and commit C1 on "main" adds ".devtool/epic/demo_epic/" artefacts (HLD, "bdd_scenarios.md", and "task_01_sample.md") so "--base main" resolves equal to "HEAD" (C1)
When "run_external_review.py run --kind principal --epic-dir demo_epic --base main --cli claude" runs with a fake "claude" binary capturing its stdin prompt
Then the command exits with code 0, stderr contains "auto-derived pre-epic base" with C0's short SHA, and the captured prompt contains a non-empty epic diff against C0 rather than an empty diff

Scenario: [ERIF-EC-04] [Tier C - Integration] Scope-disclaiming empty-diff PASS prose is rejected as unparseable_verdict while concise Verdict: PASS succeeds
Given reviewer output A reading "The commit diff is empty. This verdict covers that empty delta only; it does not sign off the architecture.\nPosition: approve\nStrongest-Objection: none\nTop-3-Risks:\n1. none\nVerdict: PASS" and reviewer output B reading "Position: approve\nStrongest-Objection: none\nTop-3-Risks:\n1. none\nVerdict: PASS\n"
When "classify_review_attempt()" evaluates output A and output B with exit code 0 and zero tree changes
Then output A returns "cls.kind" equal to "unparseable_verdict" with reason containing "scope-disclaiming PASS" (causing single-CLI "run_external_review.py" to exit with code 2 without recording a round)
And output B returns "cls.kind" equal to "verdict" and "cls.verdict" equal to "PASS"

Scenario: [ERIF-EC-05] [Tier C - Integration] rounds_in, critic_review, lifecycle_runner, and check_tasks ignore fenced ## Round headings in archives and preserve findings below embedded ## Summary or ## Findings headings
Given a "review_results.md" file containing "## Superseded Rounds" with "### Revision 1 — Round 1" whose fenced raw output block contains a literal "## Round 1" line, followed by active "## Round 1" whose body contains unfenced "## Summary" and "## Findings" subheadings above "| 1 | Important | `scripts/foo.py:12` | Bug | open |"
When "run_external_review.rounds_in()", "critic_review._parse_review_rounds()", "lifecycle_runner._recorded_review_rounds()", and "check_tasks._parse_review_rounds_summary()" parse "review_results.md"
Then all four consumers report exactly 1 active round (`Round 1`), retain the full `Important` finding row below "## Findings", and ignore the fenced "## Round 1" line inside "## Superseded Rounds"

Scenario: [ERIF-ST-03] [Tier C - Integration] --new-revision archives committed rounds monotonically with K = max(existing_revs) + 1 using post-archival source history and resets downstream parsers to active Round 1
Given an epic "demo_epic" whose "principal_review.md" already has 2 completed rounds ("## Round 1" and "## Round 2") committed in HEAD ("MAX_REVIEW_ROUNDS = 2")
When "run_external_review.py run --kind principal --epic-dir demo_epic --base HEAD^ --cli codex --new-revision" runs to record a new full-scope Round 1 (even though the pinned HEAD worktree still contains the pre-archival committed 2 rounds!) and Round 2, and "--new-revision" runs a second time to start Revision 3's Round 1 while both "lifecycle_runner" principal writers ("_apply_minor_fixes" and "_apply_aligned_fixes") and code writer ("_record_review_decisions") serialize on the canonical target lock concurrently with review recording and archival
Then the first "--new-revision" moves the original 2 rounds under top-of-file "## Superseded Rounds" as "### Revision 1 — Round 1" and "### Revision 1 — Round 2" above active "## Round 1" (sending a full-scope Round 1 prompt rather than a delta from the superseded rounds)
And the second "--new-revision" archives the second pair as "### Revision 2 — Round 1" and "### Revision 2 — Round 2" (never jumping to "Revision 3")
And "rounds_in()", "critic_review._parse_review_rounds()", "lifecycle_runner._recorded_review_rounds()", and "check_tasks._parse_review_rounds_summary()" all report strictly the active revision's Round 1

Scenario: [ERIF-AR-03] [Tier C - Integration] --new-revision on a fresh epic without existing rounds is an idempotent no-op
Given an epic "demo_epic" with no existing "principal_review.md" file (or a header-only file with zero "## Round N" sections)
When "run_external_review.py run --kind principal --epic-dir demo_epic --base HEAD^ --cli codex --new-revision" executes
Then the command exits with code 0 and writes "## Round 1" cleanly without emitting an empty "## Superseded Rounds" section
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_erif_scope_and_revision_integration.py::test_erif_hp_05_principal_auto_derives_pre_epic_parent_base_when_base_equals_head` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_erif_scope_and_revision_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_run_external_review.py tests/test_phase1a_review_and_streaming.py tests/test_mrtr_prompts_and_symmetry_integration.py tests/test_check_tasks_kanban_and_telemetry_fixes.py tests/test_lifecycle_runner.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/run_external_review.py skills/dev-implementation/resources/scripts/critic_review.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py skills/check-tasks/resources/scripts/check_tasks.py tests/test_erif_scope_and_revision_integration.py && ruff format --check tests/test_erif_scope_and_revision_integration.py && mypy skills/dev-implementation/resources/scripts/run_external_review.py skills/dev-implementation/resources/scripts/critic_review.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py skills/check-tasks/resources/scripts/check_tasks.py tests/test_erif_scope_and_revision_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/erif-task-04.xml tests/test_erif_scope_and_revision_integration.py` | exit 0; results build/test-results/erif-task-04.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Principal auto-base derivation (`run_external_review.py`, `run_principal`, `L4838-L4938`)**:
  - Note: `task_contract.git_run(root, *args, env=None, stdin=None) -> bytes` (`task_contract.py:1043`) accepts **no** `check` keyword argument, returns `bytes`, and raises `ContractError` on non-zero exit!
  - Add `_derive_epic_parent_base(root: Path, epic_dir: str, fallback_sha: str) -> tuple[str, bool]`:
    - Inside `try: ... except ContractError: return (fallback_sha, False)`:
      - Run `log_out = git_run(root, "log", "--reverse", "--format=%H", "--", f".devtool/epic/{epic_dir}").decode("utf-8", errors="replace")`.
      - Extract the first non-empty commit SHA `first_commit`; if empty, return `(fallback_sha, False)`.
      - Run `parent_sha = git_run(root, "rev-parse", "--verify", f"{first_commit}^").decode("utf-8", errors="replace").strip()`.
      - If `parent_sha` and `parent_sha != fallback_sha`: return `(parent_sha, True)`, else return `(fallback_sha, False)`.
  - In `run_principal()` (and **only** `--kind principal`, leaving `--kind code` untouched so `tests/test_phase1a_review_and_streaming.py:566-591` stays green): when `base_sha == sha`, call `_derive_epic_parent_base(root, epic_dir, base_sha)`; if derived, log `f"info: --base '{args.base}' resolves to HEAD ({sha[:7]}); auto-derived pre-epic base {effective_base[:7]} from earliest .devtool/epic/{epic_dir}/ commit"` to `stderr` and use `effective_base` for `diff_payload` / base comparisons; else fall through to `_warn_if_base_equals_head()`.
- **Scope-disclaimer `PASS` guard (`run_external_review.py`, `classify_review_attempt`, `L2839-L2881`)**:
  - Define `_SCOPE_DISCLAIMER_RE = re.compile(r"(?:verdict|pass|sign[- ]off)\s+(?:covers|applies\s+to)\s+(?:only\s+)?(?:that|this|the)\s+empty\s+(?:delta|diff)|does\s+not\s+sign\s+off\s+(?:on\s+)?the\s+(?:architecture|design|epic|implementation)|nothing\s+to\s+review\s+in\s+(?:an?\s+)?empty\s+(?:delta|diff)", re.IGNORECASE)`.
  - In `classify_review_attempt()`, before returning `"verdict"` when `verdict == "PASS"` and `not findings`: check `_SCOPE_DISCLAIMER_RE.search(out)`. When matched, return `AttemptClassification("unparseable_verdict", None, "PASS", [], "scope-disclaiming PASS on empty delta")`.
- **`--new-revision` archival & fence-aware `_SYSTEM_LEVEL2_HEADING_RE` across all 4 consumers (`LCD-2`)**:
  - Add `--new-revision` (`action="store_true"`) to `run` parser; reject `--new-revision` with `ContractError("--new-revision requires --epic-dir")` (`exit 2`) if `--epic-dir` is omitted.
  - Define `_SYSTEM_LEVEL2_HEADING_RE = re.compile(r"^##\s+Superseded\s+Rounds(?:\b|$)")`.
  - Update `rounds_in(text)` (`run_external_review.py:2224-2239`), `critic_review._parse_review_rounds(text)` (`critic_review.py:548-560`), and `lifecycle_runner.py` round-slice scanners (`_apply_minor_fixes` `L3219-L3222`, `_apply_aligned_fixes` `L3309-L3312`, and `_record_review_decisions` `L5878-L5883`) so active round slices open on `^##\s*Round\s+(\d+)\b` outside code fences and close **only** on another `^##\s*Round\s+(\d+)\b` or `_SYSTEM_LEVEL2_HEADING_RE` outside code fences (never truncating findings below `## Summary` or `## Findings` inside a round).
  - Update `lifecycle_runner._recorded_review_rounds()` (`lifecycle_runner.py:6391-6406`) and `check_tasks._parse_review_rounds_summary()` (`check_tasks.py:3720-3762`) to strip fenced code blocks before matching `^##\s+Round\s+(\d+)\b` (and terminate active round slices at `_SYSTEM_LEVEL2_HEADING_RE`) so fenced `## Round 1` text inside archived raw output never creates phantom rounds.
  - Add `archive_superseded_rounds(review_file: Path) -> int`:
    - Return `0` when `not review_file.exists()` or `not rounds_in(review_file.read_text(encoding="utf-8"))`.
    - Strip fenced code blocks to scan existing `^### Revision (\d+) — Round \d+$` headers, computing `next_rev = max((int(m.group(1)) for m in ...), default=0) + 1`.
    - Extract all active `## Round <M>` sections (outside code fences), rewrite their headings to `### Revision {next_rev} — Round <M>` with `- **Archived-At**: <ISO-8601 UTC> (superseded by --new-revision)` directly below each heading, and insert/append them inside the single top-of-file `## Superseded Rounds` section immediately below the `# ...` H1 title (and above where active `## Round 1` will be written), writing atomically via temp file + `os.replace()` under the held `review_target_lock`.
    - Invoke `archive_superseded_rounds(source_review_file)` on `history_root = source_root` under `review_target_lock` right before `_completed_rounds_count(source_root, ...)` and `_precompute_delta_inputs(snapshot_root, ..., history_root=source_root)` in `run_principal()` and `run()` when `args.new_revision` is `True` — ensuring `_precompute_delta_inputs()` reads the freshly archived `0`-round `source_root` history (producing a `Scope: full` Round 1 prompt!) rather than reading pre-archival committed rounds from `review_wt.path`!
    - Also wrap **all three** `lifecycle_runner.py` review-ledger read-modify-write blocks — the complete `principal_review.md` update blocks inside `_apply_minor_fixes` (`L3211-L3235`) and `_apply_aligned_fixes` (`L3301-L3325`) under `run_external_review.review_target_lock(self.root, f"{self.epic_slug}:principal", blocking=True)`, and the complete `review_results.md` update block inside `_record_review_decisions` (`L5853-L5918`) under `run_external_review.review_target_lock(self.root, f"{self.epic_slug}:code", blocking=True)` — and verify both principal writers concurrently against review recording and `--new-revision` archival in `ERIF-ST-03`.

## Definition of Done

- [x] `run_principal()` auto-derives `effective_base_sha` from the parent of the first `.devtool/epic/<epic_dir>/` commit when `base_sha == sha` and falls back cleanly on root-commit repositories (V2, V3) — exit 0, 9 passed (V2) & 144 passed, 3 subtests passed (V3)
- [x] `classify_review_attempt()` rejects scope-disclaiming empty-diff `PASS` prose as `unparseable_verdict` while keeping concise `Verdict: PASS` replies green (V2, V3) — exit 0, 9 passed (V2) & 144 passed, 3 subtests passed (V3)
- [x] `--new-revision` archives active rounds into top-of-file `## Superseded Rounds` with `K = max(existing_revs, default=0) + 1`, is a clean no-op when zero active rounds exist, and aligns across `rounds_in()`, `critic_review`, `lifecycle_runner`, and `check_tasks` without truncating embedded `## Summary` / `## Findings` headings (V2, V3) — exit 0, 9 passed (V2) & 144 passed, 3 subtests passed (V3)
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (V4) — exit 0, 0 lint/format/type errors across 5 files
- [x] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/erif-task-04.xml` (V5) — exit 0, 9 passed, 5/5 scenarios covered in fresh `build/test-results/erif-task-04.xml`

## Dependencies & Blockers

- Blocked by [Task 03](../../epic/external_review_isolation_and_failover/task_03_detached_runner_signals_startup_timeout_and_preflight.md).

## References & Rollback

- Reference HLD: [external_review_isolation_and_failover.md](../../epic/external_review_isolation_and_failover/external_review_isolation_and_failover.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/run_external_review.py`, `skills/dev-implementation/resources/scripts/critic_review.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, and `skills/check-tasks/resources/scripts/check_tasks.py`; delete `tests/test_erif_scope_and_revision_integration.py`.
