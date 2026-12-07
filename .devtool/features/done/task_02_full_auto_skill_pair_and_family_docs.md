---
id: "task_02_full_auto_skill_pair_and_family_docs"
status: "done"
priority: "high"
assignee: null
epic: "full-auto-mode-skills"
dueDate: null
created: "2026-12-08T00:55:00+07:00"
modified: "2026-12-07T19:07:56Z"
completedAt: "2026-12-07T19:07:56Z"
review_tier: "full"
labels: ["skills", "documentation", "governance"]
order: "a02"
---

# Task 02: Author full-auto-on and full-auto-off Skills and Arbiter Reference Protocol

Epic: [full_auto_mode_skills](../../epic/full_auto_mode_skills/full_auto_mode_skills.md)

## Requirement Analysis

Create the opt-in Full Auto Mode skill pair — `skills/full-auto-on/SKILL.md` (paired with on-demand sibling reference `skills/full-auto-on/arbiter-and-queue-protocol.md`) and `skills/full-auto-off/SKILL.md` — and add narrowly scoped armed governance exceptions (`when d3nexus:full-auto-on is armed`) to `rules/CRITICAL_RULES.md`, `skills/principal-review/SKILL.md`, and `skills/cross-model-review/SKILL.md` while keeping `rules/CRITICAL_RULES.md` `<= 8192` bytes and `<= 1000` words and leaving `skills/dev-lifecycle/SKILL.md` (`<= 2500` words) and `skills/dev-implementation/SKILL.md` (`<= 4500` words) completely untouched.

## Files

Allowed files:
- `skills/full-auto-on/SKILL.md` (new)
- `skills/full-auto-on/arbiter-and-queue-protocol.md` (new)
- `skills/full-auto-off/SKILL.md` (new)
- `rules/CRITICAL_RULES.md`
- `skills/principal-review/SKILL.md`
- `skills/cross-model-review/SKILL.md`
- `tests/test_fam_skill_contracts.py` (new)

Read-only context:
- `.devtool/epic/full_auto_mode_skills/full_auto_mode_skills.md`
- `.devtool/epic/full_auto_mode_skills/bdd_scenarios.md`
- `.devtool/epic/full_auto_mode_skills/2026-12-08-full-auto-mode-skills-design.md`
- `skills/dev-lifecycle/SKILL.md`
- `skills/dev-lifecycle/references/orchestration-roles.md`
- `tests/test_lte_docs_and_rules.py`
- `tests/test_lte_skill_mass.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:writing-skills`.
- Keeping `skills/full-auto-on/SKILL.md` concise (`< 450` words) and offloading detailed Role 2.1 Arbiter JSON examples, Stage 1 persona alignment, and stacked multi-epic recipes into `skills/full-auto-on/arbiter-and-queue-protocol.md` (with an explicit mandatory load trigger) respects progressive disclosure, keeps new file depth within grandparent `skills/`, and passes `scripts/verify.sh` Section 8 (`Every supporting skill file is referenced by something`). Note: `skill-observations/` is git-ignored host storage, so git-tracked `Allowed files` stay strictly inside `skills/` and `tests/`.
- Leaving `skills/dev-lifecycle/SKILL.md` (`2487/2500` words) and `skills/dev-implementation/SKILL.md` (`4472/4500` words) unmodified preserves `tests/test_lte_docs_and_rules.py` (`LTE-AR-06`) and guarantees zero behavioral change when Full Auto Mode is not invoked.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/full-auto-on/SKILL.md` (new): frontmatter (`name` + third-person `Use when...` `description` `< 500` chars, zero workflow summary in `description`), `d3nexus full-auto on` / `bind-epic` invocation table, Generalized Autonomous Execution Directive, Hard-Halt Safety Floor, Red Flags, and mandatory reference load trigger for `arbiter-and-queue-protocol.md`.
  - `skills/full-auto-on/arbiter-and-queue-protocol.md` (new): Stage 1 Role 2.1 alignment & `bind-epic` workflow, Role 2.1 (`ai_architect_reviewer`) 2–3 option evaluation & JSON schema, `(file_path, symbol_or_category)` `+1` pivot cap, `+1` post-Round-3 convergence pass, stacked multi-epic worktree recipe (`--allow-gate4-worktree` + `--base-ref epic/<prereq>`),Partial Queue Recovery (`## Ready-to-Land Completed Epics`), and `dev-lifecycle-core` family reconciliation summary.
  - `skills/full-auto-off/SKILL.md` (new): frontmatter (`name` + third-person `Use when...` `description` `< 500` chars), `d3nexus full-auto off --reason ...` disarm workflow, status/decision ledger audit output, and immediate restoration of standard `d3nexus:dev-lifecycle` interactive gates.
  - `rules/CRITICAL_RULES.md` (`L36-L53`, exact `8192`-byte cap): add a narrow armed exception in Rules 5 & 6 (`unless d3nexus:full-auto-on is armed, which delegates Gate 1–2 stamping and resolvable Circuit Breakers to Role 2.1 Arbiter up to Gate 5`), trimming redundant prose words so total file size stays `<= 8192` UTF-8 bytes and `<= 1000` words while preserving every required token asserted by `tests/test_fpg_governance_text.py` and `tests/test_lte_docs_and_rules.py`.
  - `skills/principal-review/SKILL.md` (`L76-L82`) & `skills/cross-model-review/SKILL.md` (`L88-L95`): add a narrow conditional clause stating that when `d3nexus:full-auto-on` is armed, Role 2.1 arbitrates non-fatal `Debatable`/soft Circuit Breakers via `d3nexus full-auto log-decision` instead of `ESCALATE`, halting before Gate 5 only on the Hard-Halt Safety Floor.
  - `tests/test_fam_skill_contracts.py` (new): automated contract suite covering `FAM-AR-02`.
- **Downstream Callers**: `tests/test_lte_docs_and_rules.py`, `tests/test_lte_skill_mass.py`, `scripts/verify.sh` (`sec_2`, `sec_3`, `sec_4`, `sec_5`, `sec_8`, `sec_10`).
- **Cross-Platform Bridges**: Discovered as `/full-auto-on` and `/full-auto-off` (`d3nexus:full-auto-on`, `d3nexus:full-auto-off`) across Claude Code, Antigravity, and Codex runtimes.
- **Target Coverage Threshold**: 100% of SDO frontmatter, word caps, link/anchor checks, required directive invariants, and family registration assertions passing.

### BDD SCENARIOS

Covers: FAM-AR-02

```gherkin
Scenario: [FAM-AR-02] [Tier C - Integration] New Full Auto skills and narrow armed governance exceptions satisfy SDO frontmatter, reference links, and byte/word caps
Given the repository containing "skills/full-auto-on/SKILL.md", "skills/full-auto-on/arbiter-and-queue-protocol.md", "skills/full-auto-off/SKILL.md", "rules/CRITICAL_RULES.md", "skills/principal-review/SKILL.md", and "skills/cross-model-review/SKILL.md"
When skill contract and static verification checks inspect frontmatter, armed exception clauses, byte/word caps, and relative links
Then both new SKILL.md files have frontmatter keys equal to ["name", "description"] with third-person "Use when" descriptions under 500 characters, "rules/CRITICAL_RULES.md" documents the narrow "full-auto-on" armed exception while staying at or below 8192 bytes and 1000 words, "skills/principal-review/SKILL.md" and "skills/cross-model-review/SKILL.md" document the armed Role 2.1 Arbiter exception, "skills/dev-lifecycle/SKILL.md" stays at or below 2500 words, "skills/dev-implementation/SKILL.md" stays at or below 4500 words, and "bash scripts/verify.sh --static-only --quiet" exits 0
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_skill_contracts.py::test_fam_ar_02_full_auto_skills_frontmatter_links_and_word_caps` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_skill_contracts.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_docs_and_rules.py tests/test_lte_skill_mass.py tests/test_fpg_governance_text.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check tests/test_fam_skill_contracts.py && ruff format --check tests/test_fam_skill_contracts.py && mypy tests/test_fam_skill_contracts.py --ignore-missing-imports --follow-imports=silent && python3 skills/doc_quality_check/resources/scripts/check_document.py skills/full-auto-on/SKILL.md skills/full-auto-on/arbiter-and-queue-protocol.md skills/full-auto-off/SKILL.md rules/CRITICAL_RULES.md skills/principal-review/SKILL.md skills/cross-model-review/SKILL.md && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/fam_task_02.xml tests/test_fam_skill_contracts.py` | exit 0; results build/test-results/fam_task_02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`AGENTS.md`; `scripts/verify.sh` `L109-L289`; `tests/test_lte_docs_and_rules.py` `L37-L41`)**: Every `skills/<name>/SKILL.md` frontmatter must have `set(keys) == {"name", "description"}` (`sec_2`), `name == p.parent.name`, zero `superpowers:` references (`sec_5`), zero `d3nexus:brainstorming` router calls inside `dev-lifecycle`/`doc-lifecycle` (`sec_10`), and every file under `skills/<name>/references/` must be referenced by filename in tracked text (`sec_8`).
- **New contract**:
  - `skills/full-auto-on/SKILL.md`:
    - `name: full-auto-on`
    - `description: Use when the user invokes /full-auto-on or requests uninterrupted end-to-end autonomous execution across lifecycle stages and review circuit breakers all the way to Gate 5.`
    - Word count `<= 450` words; embeds the Generalized Autonomous Execution Directive, CLI mapping (`d3nexus full-auto on`, `bind-epic`, `log-decision`, `bind-sha`, `complete-epic`, `render-report`), the 5 Hard-Halt codes (`TIER1_CRITICAL_CONFLICT`, `PIVOT_EXHAUSTED_FIX_LOOP`, `TTL_EXPIRED`, `INFRA_QUOTA_OR_MODEL_STOP`, `CYCLIC_OR_BROKEN_DAG`), and a mandatory load pointer to `[arbiter-and-queue-protocol.md](arbiter-and-queue-protocol.md)`.
  - `skills/full-auto-off/SKILL.md`:
    - `name: full-auto-off`
    - `description: Use when the user invokes /full-auto-off or asks to disable Full Auto Mode and restore standard interactive gate confirmations and circuit-breaker halts in dev-lifecycle.`
    - Word count `<= 250` words; runs `d3nexus full-auto off --reason ...` and `d3nexus full-auto status`, confirming Decision Ledgers remain preserved for audit while standard `d3nexus:dev-lifecycle` pauses resume immediately.
  - `skills/full-auto-on/arbiter-and-queue-protocol.md`: documents Stage 1 Role 2.1 direct vs subagent-dispatched decision logging, `bind-epic` before `--gate 1 --by full-auto`, Role 2.1 `ai_architect_reviewer` JSON contract (`2..3` options + verbatim `rationale` + `pivot_key`), stacked worktree branching (`check-prereqs --allow-gate4-worktree` + `--base-ref epic/<prereq_slug>`), `## Ready-to-Land Completed Epics (Partial Queue Recovery)`, and the `dev-lifecycle-core` family reconciliation summary.

## Definition of Done

- [x] `skills/full-auto-on/SKILL.md`, `skills/full-auto-on/arbiter-and-queue-protocol.md`, `skills/full-auto-off/SKILL.md`, and narrow armed exceptions in `rules/CRITICAL_RULES.md` (`<= 8192` bytes), `skills/principal-review/SKILL.md`, and `skills/cross-model-review/SKILL.md` satisfy SDO frontmatter, caps, and progressive-disclosure contracts (V2, V3, V4, V5) — exit 0 (`full-auto-on` 437 words, `full-auto-off` 177 words, `CRITICAL_RULES.md` 8064 bytes / 952 words)
- [x] `FAM-AR-02` passes in `tests/test_fam_skill_contracts.py` with JUnit XML written to `build/test-results/fam_task_02.xml` (V2, V5) — exit 0, 12 passed
- [x] Existing token-economy skill mass and governance text regression suites pass without regressions (V3) — exit 0, 40 passed
- [x] `ruff`, `mypy`, `check_document.py`, and `scripts/verify.sh --static-only --quiet` pass with exit 0 (V4) — exit 0, 6 documents / 0 findings, static verify PASS

## Dependencies & Blockers

- None (Wave 1 root task, parallel with Task 01).

## References & Rollback

- Reference HLD: [full_auto_mode_skills.md](../../epic/full_auto_mode_skills/full_auto_mode_skills.md)
- Rollback: Delete `skills/full-auto-on/`, `skills/full-auto-off/`, and `tests/test_fam_skill_contracts.py`.
