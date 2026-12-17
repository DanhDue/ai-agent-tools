# Fix Plan — Cross-Model Review Round 2 (`kit_foundation_hygiene_and_memory`)

- **Candidate SHA reviewed**: `21bd21035ccae517daedd34aaae06cd2cc70fef2`
- **Planner / Arbiter**: Role 2.1 AI Architect & Reviewer (`gemini-4-carbon-high`, `+1` Post-Round-2 Convergence Pass per `arbiter-and-queue-protocol.md §3.3`, trigger `MAX_ROUNDS_BLOCKERS_REMAINING`)
- **Target Executor**: Role 2.3 `review-fixer` (`apply-plan` mode)
- **Findings fixed in this round**: `#1` (`Important` — `scripts/resume_context.py:_stamp_status_done_in_doc`)

---

## 1. Autonomous Circuit-Breaker Decisions

- **Trigger & Target**: `MAX_ROUNDS_BLOCKERS_REMAINING` at `scripts/resume_context.py:_stamp_status_done_in_doc` (`pivot_key`: `scripts/resume_context.py::_stamp_status_done_in_doc`, category `wrapped_status_precedence`).
- **Selected Option `C` over Options `A` and `B`**:
  - **Option `A`** (reordering sequential `status_patterns` so top-level bold precedes blockquoted `Status`) fails when a standalone spec uses a top-of-file `> **Status**: Draft` metadata callout followed later by a body `- **Status**:` example, and keeps unbolded `> Status:` stampable.
  - **Option `B`** (`min(matches, key=lambda m: m.start())` across all three patterns including unbolded `> Status:` and plain `Status:`) leaves unbolded `> Status:` in quoted body prose eligible for stamping when no header exists (Red-Team Risk #2) and lets plain `Status:` outrank bold `**Status**:` metadata.
  - **Option `C` (Selected)**: Two-tier earliest-offset matching restoring `79c5dde3` / `d619f8b5` metadata scope with continuation-specific wrapping:
    1. **Tier 1 (`_BOLD_STATUS_PATTERNS`)**: Search both disjoint bold metadata patterns — top-level `^((?:-\s*)?\*\*Status(?:\*\*:\s*|:\*\*\s*))` + `_WRAPPED_CONTINUATION_RE` and blockquoted `^(>\s*(?:-\s*)?\*\*Status(?:\*\*:\s*|:\*\*\s*))` + `_BLOCKQUOTED_WRAPPED_CONTINUATION_RE` — pick `earliest = min(matches, key=lambda m: m.start())`, and replace strictly `[earliest.start() : earliest.end()]` with `f"{earliest.group(1)}{done_label}"`.
    2. **Tier 2 (`(_PLAIN_STATUS_RE,)`)**: Only when no bold `**Status**:` / `**Status:**` exists anywhere in the document, match top-level `^(Status:\s*)` + `_WRAPPED_CONTINUATION_RE` (excluding unbolded `> Status:` in quoted prose), falling back to `# H1` insertion.

---

## 2. Finding-by-Finding Verification Table

| # | Severity | Location | Assessment | Evidence (`file:line` & Approved Contract) | Proposed action |
|---|---|---|---|---|---|
| 1 | Important | `scripts/resume_context.py:_stamp_status_done_in_doc` (`L1600-L1630`) | `Valid` | `dda8135b` placed `^(>\s*(?:-\s*)?(?:\*\*Status(?:\*\*:\s*\|:\*\*\s*)\|Status:\s*))` first in `status_patterns` (`L1601-1609`) and looped sequentially (`L1627-1629`), so `pat.search(text)` scans the entire document for `>` before trying top-level `**Status**:` (`L1611-1618`), overwriting a later quoted `> **Status**:` / `> Status:` callout instead of an earlier top-level `- **Status**:` header (Red-Team Risk #1) and widening scope to unbolded `> Status:` in quoted prose (Red-Team Risk #2). Pre-Round-1 (`79c5dde3` / `d619f8b5`) matched earliest bold `**Status**:` (optional `>`) first and excluded unbolded `> Status:`. Note: Red-Team Risk #3 (`_is_paused_status`) is not a Round 2 finding and its word-bounded `quota` behavior is pinned by frozen `bdd_scenarios.md:82` (`KFHM-EC-05`), so `_is_paused_status` MUST NOT be altered. | `fix` |

---

## 3. Exact File Edits (Role 2.3 `review-fixer`)

> **Hard Rules**:
> - Touch **ONLY** `scripts/resume_context.py`, `tests/test_kfhm_resume_context_memory_integration.py` (`task_03` `Allowed files`), and `.devtool/epic/kit_foundation_hygiene_and_memory/review_results.md` (via `record-decision`).
> - **NEVER** edit `.devtool/epic/kit_foundation_hygiene_and_memory/bdd_scenarios.md`, `handoff.md`, `kit_foundation_hygiene_and_memory.md`, `2026-12-17-kit-foundation-hygiene-and-memory-design.md`, or `task_*.md`.
> - **NEVER** coin new `[KFHM-XX-NN]` bracketed scenario IDs in docstrings or test names (`bdd_scenarios.md` is frozen and `check_bdd_traceability.py` rejects unregistered tags).
> - **NEVER** open, grep, glob, or list `*.vi.md`.

### Edit A — `scripts/resume_context.py` (`L1581-L1637`)

1. Immediately above `def _stamp_status_done_in_doc(text: str, today: str) -> str:` (`L1582`), define the pre-compiled two-tier status patterns (notice `|Status:\s*` is removed from the blockquoted pattern so unbolded `> Status:` in quoted body prose is never matched):
   ```python
   _BOLD_STATUS_PATTERNS: tuple[re.Pattern[str], ...] = (
       re.compile(
           r"^((?:-\s*)?\*\*Status(?:\*\*:\s*|:\*\*\s*))[^\n\r]*"
           + _WRAPPED_CONTINUATION_RE
           + r"(?=\r?$)",
           re.MULTILINE | re.IGNORECASE,
       ),
       re.compile(
           r"^(>\s*(?:-\s*)?\*\*Status(?:\*\*:\s*|:\*\*\s*))[^\n\r]*"
           + _BLOCKQUOTED_WRAPPED_CONTINUATION_RE
           + r"(?=\r?$)",
           re.MULTILINE | re.IGNORECASE,
       ),
   )
   _PLAIN_STATUS_RE = re.compile(
       r"^(Status:\s*)[^\n\r]*" + _WRAPPED_CONTINUATION_RE + r"(?=\r?$)",
       re.MULTILINE | re.IGNORECASE,
   )
   ```
2. Inside `_stamp_status_done_in_doc(text: str, today: str) -> str:`, replace `status_patterns = (...)` and `for pat, repl in status_patterns:` (`L1600-L1630`) with earliest-offset selection per tier and exact span replacement:
   ```python
       for tier_patterns in (_BOLD_STATUS_PATTERNS, (_PLAIN_STATUS_RE,)):
           matches = [m for pat in tier_patterns if (m := pat.search(text)) is not None]
           if matches:
               earliest = min(matches, key=lambda m: m.start())
               return (
                   text[: earliest.start()]
                   + f"{earliest.group(1)}{done_label}"
                   + text[earliest.end() :]
               )
   ```
   Keep the YAML frontmatter handling (`L1585-L1598`) and `# H1` fallback (`L1631-L1636`) unchanged.

### Edit B — `tests/test_kfhm_resume_context_memory_integration.py` (NO new `[KFHM-*]` tags!)

1. Keep all existing assertions in `test_kfhm_hp_05_wrapped_multiline_status_stamping_preserves_sub_bullets` (`L269-L375`) completely intact (including `blockquote_doc` with top-of-file `> **Status**: Draft (\n>   wrapped callout continuation)` and `blockquote_tab_doc` with `> - **Status**: In Progress\n>\ttab-indented continuation\n> Status: Draft`).
2. Add a new test function `test_stamp_status_done_earliest_bold_offset_and_quoted_plain_exclusion(tmp_path: Path) -> None` at the end of `tests/test_kfhm_resume_context_memory_integration.py` (using a plain docstring with **NO** `[KFHM-*]` tag) proving all three precedence invariants end-to-end and via direct helper calls:
   ```python
   def test_stamp_status_done_earliest_bold_offset_and_quoted_plain_exclusion(
       tmp_path: Path,
   ) -> None:
       """Earliest bold Status metadata wins by document offset across top-level and blockquoted headers, while unbolded quoted Status prose is never stamped."""
       home = tmp_path / "home"
       repo = tmp_path / "repo"
       env = _isolated_env(home, repo)
       _init_git_repo(repo, env)

       # 1. End-to-end --complete-standalone: early top-level wrapped '- **Status**:' followed later by blockquoted '> **Status**:'
       spec_path = (
           repo / "docs" / "superpowers" / "specs" / "2026-12-17-offset-order-design.md"
       )
       spec_path.parent.mkdir(parents=True, exist_ok=True)
       spec_path.write_text(
           "# Offset Order Design\n\n"
           "- **Status**: Draft (\n"
           "  wrapped header)\n"
           "  - header sub note\n\n"
           "## Quoted Callout Example\n\n"
           "> **Status**: Quoted example (\n"
           ">   quoted continuation)\n",
           encoding="utf-8",
       )
       proc = _run_resume(
           repo,
           env,
           "--complete-standalone",
           "offset_order",
           "Verify earliest status offset precedence",
           "--no-sync-title",
       )
       assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
       stamped_spec = spec_path.read_text(encoding="utf-8")
       assert "- **Status**: Done (" in stamped_spec
       assert "wrapped header)" not in stamped_spec
       assert "  - header sub note\n" in stamped_spec
       assert (
           "> **Status**: Quoted example (\n>   quoted continuation)\n" in stamped_spec
       )

       # 2. Direct helper check for exact deterministic output on header-before-quote
       header_then_quote = (
           "# Spec\n\n"
           "- **Status**: Draft (\n"
           "  wrapped header)\n\n"
           "> **Status**: Quoted example (\n"
           ">   quoted continuation)\n"
       )
       assert resume_context._stamp_status_done_in_doc(
           header_then_quote, "2026-12-17"
       ) == (
           "# Spec\n\n"
           "- **Status**: Done (2026-12-17)\n\n"
           "> **Status**: Quoted example (\n"
           ">   quoted continuation)\n"
       )

       # 3. Symmetric inverse: early top-of-file '> **Status**:' callout header followed later by body '- **Status**:' example
       quote_header_then_body = (
           "# Spec\n\n"
           "> **Status**: Draft (\n"
           ">   wrapped callout header)\n\n"
           "## Body Example\n\n"
           "- **Status**: Body example (\n"
           "  body continuation)\n"
       )
       assert resume_context._stamp_status_done_in_doc(
           quote_header_then_body, "2026-12-17"
       ) == (
           "# Spec\n\n"
           "> **Status**: Done (2026-12-17)\n\n"
           "## Body Example\n\n"
           "- **Status**: Body example (\n"
           "  body continuation)\n"
       )

       # 4. Red-Team Risk #2: unbolded '> Status:' in quoted body prose is ignored (inserts '- **Status**: Done' after H1)
       quoted_plain_only = (
           "# Spec Without Header\n\n"
           "Body paragraph quoting upstream output:\n\n"
           "> Status: Pending upstream review\n"
           ">   indented quoted detail\n"
       )
       assert resume_context._stamp_status_done_in_doc(
           quoted_plain_only, "2026-12-17"
       ) == (
           "# Spec Without Header\n\n"
           "- **Status**: Done (2026-12-17)\n\n"
           "Body paragraph quoting upstream output:\n\n"
           "> Status: Pending upstream review\n"
           ">   indented quoted detail\n"
       )
   ```

---

## 4. Tier 1 Scoped Test, Lint, Typecheck & Traceability Verification Commands

Run **strictly Tier 1 scoped checks only** (repo-wide `pytest` and `tests/e2e/` are forbidden in intermediate fix rounds):

```bash
ruff format scripts/resume_context.py tests/test_kfhm_resume_context_memory_integration.py
ruff check scripts/resume_context.py tests/test_kfhm_resume_context_memory_integration.py
ruff format --check scripts/resume_context.py tests/test_kfhm_resume_context_memory_integration.py
mypy scripts/resume_context.py tests/test_kfhm_resume_context_memory_integration.py --ignore-missing-imports --follow-imports=silent
python3 skills/dev-implementation/resources/scripts/check_bdd_traceability.py plan --scenarios .devtool/epic/kit_foundation_hygiene_and_memory/bdd_scenarios.md --tasks .devtool/epic/kit_foundation_hygiene_and_memory/task_*.md
python3 -m pytest -q --tb=short --maxfail=3 tests/test_kfhm_resume_context_memory_integration.py scripts/test_resume_context.py tests/test_phase2b_cli_and_stage4.py -k "not slow"
```

---

## 5. Commit & `record-decision` Commands (Role 2.3 `review-fixer`)

1. Stage and commit the code and test fixes (universal commit format, **no trailer lines**):
   ```bash
   git add scripts/resume_context.py tests/test_kfhm_resume_context_memory_integration.py
   git commit -m "[KIT_FOUNDATION_HYGIENE_AND_MEMORY] Fix round 2 wrapped status offset precedence and quoted plain exclusion"
   ```
2. Capture `<fix_sha>` (`git rev-parse --short HEAD`) and record `fixed in <fix_sha>` for Round 2 Finding `#1`:
   ```bash
   python3 skills/dev-implementation/resources/scripts/run_external_review.py record-decision --epic-dir kit_foundation_hygiene_and_memory --round 2 --finding 1 --decision "fixed in <fix_sha>"
   python3 skills/dev-implementation/resources/scripts/run_external_review.py check --epic-dir kit_foundation_hygiene_and_memory
   ```
3. Commit the recorded Round 2 decision and report `<fix_sha>` back to Role 2.2 Orchestrator (for `d3nexus full-auto bind-sha` and `--force` Round 3 delta verification):
   ```bash
   git add .devtool/epic/kit_foundation_hygiene_and_memory/review_results.md
   git commit -m "[KIT_FOUNDATION_HYGIENE_AND_MEMORY] Record review decisions for round 2"
   ```
