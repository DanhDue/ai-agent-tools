# Cross-Model Review: lean_factory_workflow_hardening

## Round 1

- **Date**: 2026-12-16T17:15:01Z
- **SHA**: f8705ad6860489c19e0d5e9c1ed34b002e97eb56
- **Base**: main
- **CLI**: agy
- **Profile**: trananh
- **Model**: claude-opus-5-5-high
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: anthropic
- **Skipped**: agy/duedd: SKIPPED (exhausted); agy/hau: SKIPPED (exhausted); agy/tess: SKIPPED (exhausted); agy/d3molt: SKIPPED (exhausted); agy/khe: SKIPPED (disabled); agy/mommy: SKIPPED (disabled); agy/thau03880: SKIPPED (disabled)
- **Position**: concerns
- **Strongest-Objection**: release.sh now runs verify.sh on the full dirty working tree but commits, tags and pushes only the manifest/CHANGELOG paths, so the released commit is no longer the verified tree.
- **Raw log**: `build/reviews/lean_factory_workflow_hardening_code_round1_f8705ad.raw.log`

### Red-Team Top-3 Risks

1. A dirty, uncommitted change makes verify.sh pass, and release.sh then tags and pushes a commit without it to every installed machine.
2. `d3nexus charter init` on consumer repos emits load-bearing globs that match only gitignored files, so `doctor` and readiness warn straight after init.
3. External reviews still get the 900 s default idle kill whenever the runner's idle watchdog is disabled.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | scripts/release.sh:L62-L107 | verify.sh checks the dirty working tree, but `git commit --only -- "${RELEASE_PATHS[@]}"` leaves out every other dirty tracked or untracked file, so the tagged/pushed commit differs from the verified tree. Proposed: before Step 1, abort (unless an explicit `--allow-dirty` is passed) when `git status --porcelain` lists anything outside RELEASE_PATHS and the known bookkeeping exemptions (`.vscode/settings.json`, quota_dashboard.html), or run verify on a clean checkout of the release commit. | fixed in 10f561c0 |
| 2 | Important | scripts/project_charter.py:_discover_repo_files | the `os.walk` union ignores `.gitignore`, so `scaffold_charter` keeps globs such as `infra/**` that match no tracked file (reproduced; `doctor` warns right after `init`), and it walks `.venv`, `.dart_tool` and `Pods`. Proposed: inside a git work tree use only `git ls-files -z --cached --others --exclude-standard`, keep the pruned walk only as the non-git fallback, and add a test with a gitignored `infra/`. | fixed in 10f561c0 |
| 3 | Minor | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:_effective_review_idle_timeout | when the runner's idle timeout is 0 or None, no `--idle-timeout` is passed and run_external_review.py applies its 900 s default, below the 1800 s floor. Proposed: forward `--idle-timeout 0` when disabled, or always forward `max(value, 1800.0)`. | fixed in 10f561c0 |
| 4 | Minor | scripts/doctor.py:_LEADING_PLACEHOLDER_RE | `(?:\b\|:\|$)` matches `todo-cli check`, wrongly failing `quality_manifests`. Proposed: require whitespace or `:` or end of string after the word, e.g. `(?=\s\|:\|$)`. | fixed in 10f561c0 |
| 5 | Minor | scripts/doctor.py:_check_base_branch | the dirty-file check reads the current checkout, not the base checkout the HLD describes. Proposed: limit the check to when HEAD is the base ref, or label it as current-checkout dirtiness. | fixed in 10f561c0 |
| 6 | Minor | scripts/project_charter.py:main(init) | a CharterError from `scaffold_charter` exits 2, but the HLD says 1. Proposed: return 1 on CharterError. | fixed in 10f561c0 |
| 7 | Minor | scripts/tune_lifecycle.py:_build_recommendations | `LOOSEN` is never emitted, although the HLD goal lists TIGHTEN, LOOSEN and HOLD. Proposed: emit LOOSEN when `avg_code_rounds <= 2.0`, there are no escapes and the review-tier ratio is high, or record the deferral. | fixed in 10f561c0 |
| 8 | Minor | scripts/agy_dispatch.py:_execute_launch | the startup idle window from commit 26690424 changes production watchdog behaviour outside any task, with no BDD coverage. Proposed: add a targeted test or note it in task_02's deviations. | fixed in 10f561c0 |
| 9 | Minor | skills/dev-implementation/resources/scripts/check_task_contract.py:check_frontmatter_review_tier | task files with CRLF line endings fail the `startswith("---\n")` check, so `review_tier` validation is silently skipped. Proposed: normalise line endings before parsing the frontmatter. | fixed in 10f561c0 |

Raw output:

```text
Position: concerns
Strongest-Objection: release.sh now runs verify.sh on the full dirty working tree but commits, tags and pushes only the manifest/CHANGELOG paths, so the released commit is no longer the verified tree.
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-16T17:29:22Z
- **SHA**: fd0ca91bd0f8a5e34501b81b4e021d552939b684
- **Base**: main
- **CLI**: agy
- **Profile**: trananh
- **Model**: claude-opus-5-5-high
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Family**: anthropic
- **Skipped**: agy/duedd: SKIPPED (status:INELIGIBLE); agy/hau: SKIPPED (status:INELIGIBLE); agy/tess: SKIPPED (status:INELIGIBLE); agy/d3molt: SKIPPED (status:INELIGIBLE); agy/khe: SKIPPED (disabled); agy/mommy: SKIPPED (disabled); agy/thau03880: SKIPPED (disabled)
- **Scope**: delta from round 1 (f8705ad)
- **Position**: approve
- **Strongest-Objection**: none
- **Raw log**: `build/reviews/lean_factory_workflow_hardening_code_round2_fd0ca91.raw.log`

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
