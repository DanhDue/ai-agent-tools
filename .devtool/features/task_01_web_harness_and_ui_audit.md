---
id: "task_01_web_harness_and_ui_audit"
status: "todo"
priority: "high"
assignee: null
epic: "quality_providers_bootstrap_and_stage4_integration"
dueDate: null
created: "2026-12-21T13:25:00+07:00"
modified: "2026-12-21T13:25:00+07:00"
completedAt: null
labels: ["feature", "web-quality"]
order: "a01"
review_tier: "full"
---

# Task 01: Web Playwright Harness & UI Audit Hardening

Epic: [quality_providers_bootstrap_and_stage4_integration](../epic/quality_providers_bootstrap_and_stage4_integration/quality_providers_bootstrap_and_stage4_integration.md)

## Requirement Analysis

Resolve three web quality provider defects (`#2055`, `#0053`, `#2371`; `LCD-1`):

1. **`argparse.REMAINDER` on `--test-cmd` (`#2055`)**: Update `skills/web-quality-check/resources/scripts/run_playwright_harness.py` (`L320-L355`) so `--test-cmd` uses `nargs=argparse.REMAINDER, required=True`, strips an optional leading `"--"` separator token, and calls `parser.error("--test-cmd requires at least one command token")` (exit `2`) when empty, allowing child flags like `npx --no-install playwright test --project chromium` to forward cleanly.
2. **Framework build-dir exclusions & Vietnamese reduplicative allowlist (`#0053`)**: In `skills/web-quality-check/resources/scripts/audit_ui_state_and_styles.py` (`L29-L42`, `L495-L505`, `L888-L908`), add `".next"`, `".svelte-kit"`, and `".nuxt"` to `EXCLUDED_DIRS` (alongside existing `"dist"`, `".astro"`, `"target"`), and add `REDUPLICATIVE_ALLOWLIST = frozenset({"song", "từ", "luôn", "mãi", "nhanh", "chậm", "nhẹ", "nhỏ", "dần", "lần", "ngày", "mỗi"})` applied identically in both `_duplicate_phrase_counts()` and `audit_text_truncation_and_overflow()`.
3. **Spaced `className =` matching & per-page stylesheet scoping (`#2371`, `LCD-1`)**: Update `CLASS_REF_PATTERN` (`L53`) to `re.compile(r"""(?:class|className)\s*=\s*['"]([^'"]+)['"]""")`. Add `_resolve_page_stylesheets(cf: Path, content: str, repo_root: Path) -> set[str] | None` so pages declaring resolvable local `<link rel="stylesheet" href="...">` sheets are audited against those linked sheets plus inline `<style>` blocks (`"not defined in any stylesheet linked by this page."`), while pages/partials without local `<link>` tags fall back to repo-wide `defined_classes` with accurate wording (`"not defined in any stylesheet of the repository."`).

## Files

Allowed files:
- `skills/web-quality-check/resources/scripts/run_playwright_harness.py`
- `skills/web-quality-check/resources/scripts/audit_ui_state_and_styles.py`
- `tests/test_qpbs_web_harness_and_ui_audit_integration.py` (new)

Read-only context:
- `.devtool/epic/quality_providers_bootstrap_and_stage4_integration/quality_providers_bootstrap_and_stage4_integration.md`
- `.devtool/epic/quality_providers_bootstrap_and_stage4_integration/bdd_scenarios.md`
- `tests/test_ohk_web_ui_audit.py`
- `tests/test_v142_quality_providers.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Applying `REDUPLICATIVE_ALLOWLIST` and spaced `CLASS_REF_PATTERN` inside both `_duplicate_phrase_counts()` / `_extract_referenced_classes()` and the foreground audit loops guarantees base-ref diff filtering (`_filter_preexisting_base_findings`) stays symmetric.
- Snapshot `.devtool/state/` excluding `quality_active.json`, `.quality_active.lock`, `*.lock`, `*.tmp`, and `.tmp-*` in `QPBS-HP-01` as the live-store sentinel.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/web-quality-check/resources/scripts/run_playwright_harness.py` (`359` lines): `main` (`L319-L355`).
  - `skills/web-quality-check/resources/scripts/audit_ui_state_and_styles.py` (`1215` lines): `EXCLUDED_DIRS` (`L29-L42`), `CLASS_REF_PATTERN` (`L53`), `_duplicate_phrase_counts` (`L495-L505`), `audit_orphaned_classes_and_styles` (`L745-L830`), `audit_text_truncation_and_overflow` (`L833-L910`), plus new `REDUPLICATIVE_ALLOWLIST` and `_resolve_page_stylesheets`.
- **Downstream Callers**: `tests/test_ohk_web_ui_audit.py`, `tests/test_v142_quality_providers.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: QPBS-HP-01, QPBS-EC-01, QPBS-ST-01, QPBS-AR-01, QPBS-FR-01

```gherkin
Scenario: [QPBS-HP-01] [Tier C - Integration] run_playwright_harness forwards dashed --test-cmd flags via argparse.REMAINDER and audit_ui_state_and_styles passes clean pages with Vietnamese reduplicatives and live-store sentinel intact
Given a temporary web project containing "src/styles.css" defining ".hero-card", "src/index.html" linking "styles.css" and rendering Vietnamese prose "Chạy song song và từ từ tăng tốc", and a stub test runner invoked via "--cwd <proj> --test-cmd <python> -c ... --no-install --project chromium", alongside a pre-run snapshot of checkout ".devtool/state/" excluding "quality_active.json", ".quality_active.lock", "*.lock", "*.tmp", and ".tmp-*"
When "run_playwright_harness.main()" and "audit_ui_state_and_styles.run_all_ui_reviews()" execute against the temporary project
Then "run_playwright_harness.main()" exits 0 forwarding "--no-install" and "--project chromium" intact to the child command, "audit_ui_state_and_styles.run_all_ui_reviews()" returns "status == 'PASS'" with 0 findings (exempting "song song" and "từ từ"), and the post-run ".devtool/state/" snapshot matches the pre-run snapshot byte-for-byte

Scenario: [QPBS-EC-01] [Tier C - Integration] audit_ui_state_and_styles excludes .next, .svelte-kit, and .nuxt build outputs and catches spaced className assignments while keeping true duplicate prose flagged
Given a temporary web project with unreferenced classes inside ".next/out.html", ".svelte-kit/generated.html", and ".nuxt/app.html", a DOM script "src/view.js" containing "el.className = 'ghost-badge'", and "src/page.html" containing genuine duplicate prose "hello hello" alongside allowed Vietnamese "luôn luôn" and "mãi mãi"
When "audit_ui_state_and_styles.run_all_ui_reviews()" executes
Then 0 findings originate from ".next/", ".svelte-kit/", or ".nuxt/", "src/view.js" produces an "orphaned_class" finding for "'ghost-badge'", and "src/page.html" flags "'hello'" as "duplicate_text" while emitting 0 findings for "luôn luôn" and "mãi mãi"

Scenario: [QPBS-ST-01] [Tier C - Integration] audit_ui_state_and_styles scopes orphaned_class checks to page-linked local stylesheets when resolvable and falls back to repo-wide sheets otherwise
Given a temporary web project with "src/a.css" defining ".only-in-a", "src/b.css" defining ".only-in-b", "src/page.html" linking only "<link rel='stylesheet' href='a.css'>" while referencing both ".only-in-a" and ".only-in-b", and a partial "src/fragment.jsx" with no "<link>" tags referencing ".only-in-b" and ".nowhere"
When "audit_ui_state_and_styles.audit_orphaned_classes_and_styles()" runs
Then "src/page.html" flags ".only-in-b" with message containing "'not defined in any stylesheet linked by this page.'" while passing ".only-in-a", and "src/fragment.jsx" passes ".only-in-b" while flagging ".nowhere" with message containing "'not defined in any stylesheet of the repository.'"

Scenario: [QPBS-AR-01] [Tier C - Integration] audit_ui_state_and_styles base-ref filtering shares REDUPLICATIVE_ALLOWLIST and spaced CLASS_REF_PATTERN so pre-existing findings are suppressed consistently
Given a temporary git repository whose "main" branch already has "src/view.js" with "el.className = 'old-orphan'" and "src/page.html" with "song song"
When a feature branch edits an unrelated line in "src/view.js" and adds "el.className = 'new-orphan'" and "audit_ui_state_and_styles.run_all_ui_reviews(base_ref='main')" runs
Then "'old-orphan'" is suppressed by base-ref filtering, "'new-orphan'" is reported as "orphaned_class", and "song song" emits 0 findings

Scenario: [QPBS-FR-01] [Tier C - Integration] run_playwright_harness rejects empty --test-cmd and bare -- separator cleanly with exit code 2
Given CLI invocations "['--cwd', '<tmp>', '--test-cmd']" and "['--cwd', '<tmp>', '--test-cmd', '--']"
When "run_playwright_harness.main()" parses each argv vector
Then both invocations fail fast with SystemExit code 2 and stderr containing "'--test-cmd requires at least one command token'"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_qpbs_web_harness_and_ui_audit_integration.py::test_qpbs_hp_01_playwright_remainder_and_clean_reduplicatives` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_qpbs_web_harness_and_ui_audit_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ohk_web_ui_audit.py tests/test_v142_quality_providers.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/web-quality-check/resources/scripts/audit_ui_state_and_styles.py tests/test_qpbs_web_harness_and_ui_audit_integration.py && ruff format --check skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/web-quality-check/resources/scripts/audit_ui_state_and_styles.py tests/test_qpbs_web_harness_and_ui_audit_integration.py && mypy skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/web-quality-check/resources/scripts/audit_ui_state_and_styles.py tests/test_qpbs_web_harness_and_ui_audit_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/qpbs-task-01.xml tests/test_qpbs_web_harness_and_ui_audit_integration.py` | exit 0; results build/test-results/qpbs-task-01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/web-quality-check/resources/scripts/run_playwright_harness.py:319-355`)**:
  - Change `--test-cmd` to `nargs=argparse.REMAINDER, required=True`; normalize `test_cmd = list(args.test_cmd)`, strip leading `"--"` if `test_cmd and test_cmd[0] == "--"`, and call `parser.error("--test-cmd requires at least one command token")` when `not test_cmd`.
- **Source (`skills/web-quality-check/resources/scripts/audit_ui_state_and_styles.py:29-55, 495-505, 745-910`, `LCD-1`)**:
  - Add `".next"`, `".svelte-kit"`, `".nuxt"` to `EXCLUDED_DIRS`.
  - Add `REDUPLICATIVE_ALLOWLIST = frozenset({"song", "từ", "luôn", "mãi", "nhanh", "chậm", "nhẹ", "nhỏ", "dần", "lần", "ngày", "mỗi"})` and skip matched phrases where `phrase.lower() in REDUPLICATIVE_ALLOWLIST` in both `_duplicate_phrase_counts` and `audit_text_truncation_and_overflow`.
  - Update `CLASS_REF_PATTERN` to `re.compile(r"""(?:class|className)\s*=\s*['"]([^'"]+)['"]""")` and include `*.js` / `*.ts` in `audit_orphaned_classes_and_styles` candidate discovery when `target_files is None` (or when passed in `target_files`) so DOM-builder scripts (`src/view.js`) are audited.
  - Implement `_resolve_page_stylesheets(cf: Path, content: str, repo_root: Path) -> set[str] | None` for `.html`/`.astro`/`.jinja`/`.jinja2` files with local `<link ... rel="stylesheet" ... href="...">` tags: resolve each local href (skipping external/interpolated URLs and stripping `?query`/`#hash`) against `cf.parent` or `repo_root`; only when `>= 1` local sheet exists and all resolve to readable files inside `repo_root` return `linked_classes | _extract_defined_classes_from_component(content)` and emit `"not defined in any stylesheet linked by this page."`; otherwise use repo-wide `defined_classes` and emit `"not defined in any stylesheet of the repository."`

## Definition of Done

- [ ] `run_playwright_harness.py` forwards dashed `--test-cmd` flags via `argparse.REMAINDER`, strips optional leading `"--"`, and exits `2` on empty `--test-cmd` (V2, V3)
- [ ] `audit_ui_state_and_styles.py` excludes `.next`/`.svelte-kit`/`.nuxt`, exempts `REDUPLICATIVE_ALLOWLIST` across audit and base-ref filtering, matches spaced `className =`, and enforces per-page vs repo-wide stylesheet scoping with accurate messages (V2, V3)
- [ ] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (V4)
- [ ] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/qpbs-task-01.xml` (V5)

## Dependencies & Blockers

- Blocked by: None (Wave 1).

## References & Rollback

- Reference HLD: [quality_providers_bootstrap_and_stage4_integration.md](../epic/quality_providers_bootstrap_and_stage4_integration/quality_providers_bootstrap_and_stage4_integration.md)
