---
id: "task_02_doc_linter_hardening_and_quota_hot_reload"
status: "done"
priority: "high"
assignee: null
epic: "account_safety_doc_linter_and_shared_contracts"
dueDate: null
created: "2026-12-18T10:55:00+07:00"
modified: "2026-12-18T05:35:20Z"
completedAt: "2026-12-18T05:35:20Z"
labels: ["architecture", "concurrency", "feature"]
order: "a02"
review_tier: "full"
---

# Task 02: Harden check_document.py CommonMark Fences, stateDiagram-v2 Lexer Lint, file:/// and Tracked Links, and Add agy_quota.py Sibling Hot-Reload

Epic: [account_safety_doc_linter_and_shared_contracts](../../epic/account_safety_doc_linter_and_shared_contracts/account_safety_doc_linter_and_shared_contracts.md)

## Requirement Analysis

Close five mechanical Markdown/Mermaid linter gaps and one long-lived quota daemon hot-reload gap (`Obs 0047, 2032, 2175, 2364, 2397, 2034`; `LCD-2`, Guardrail #1):

1. **CommonMark fence-aware scanner & narrowed `^###\s+Task\s+\d+\b` ToC matching (`Obs 2175, 2397`)**: In `skills/doc_quality_check/resources/scripts/check_document.py`, introduce `_iter_fence_states(raw_lines: list[str]) -> tuple[list[tuple[int, str]], bool]` implementing CommonMark backtick/tilde fence opening/closing (`` ^ {0,3}(`{3,}|~{3,}) ``) and share it across `strip_code`, unbalanced-fence checks, `headings`, `require_toc`, and `heading_structure`. Narrow `require_toc` plan-task discovery from `r"^###\s+Task\s+"` to `r"^###\s+Task\s+\d+\b"` so prose subsections (`### Task Contract Additions`) never demand ToC entries while numbered tasks (`### Task 1: ...`) remain enforced.
2. **`stateDiagram-v2` transition label lexer lint (`Obs 0047`)**: Inside fenced `stateDiagram-v2` blocks, ignore `%%` comments, `note left/right of` lines, and `state` declaration/alias lines (`r'^state\s+(?:"[^"]*"|\S+)(?:\s+as\s+\w+)?\b'`); on remaining `r"^.+?-->.+?:\s*(.+)$"` transition lines, flag post-colon `;`, `->`, and `--` tokens.
3. **`file:///` URI resolution & git-index `(st_mtime_ns, st_size)`-keyed `O(1)` `--check-tracked-links` (`Obs 2032, 2364`, `LCD-2`, Guardrail #1)**: Add `_resolve_local_link_target(doc_path, link)` parsing `file://` URIs via `urllib.parse.urlparse` + `unquote` (rejecting non-empty non-`localhost` netlocs and stripping `#L...` fragments). Add opt-in `--check-tracked-links` (`check_file(..., check_tracked_links: bool = False)`) backed by `_GIT_INDEX_PATH_CACHE` (`git -C <resolved_root> rev-parse --git-path index`) and `_TRACKED_INDEX_CACHE` keyed by `(resolved_root, idx_mtime_ns, idx_size)` populated via a single `git -C <resolved_root> ls-files -z` subprocess per index state over `.resolve()`-canonicalized paths (handling macOS `/var` -> `/private/var` worktree symlinks and immediately observing `git add` in-process).
4. **Quota daemon sibling-module `(resolved_path, st_mtime_ns, st_size)` hot-reload & composite `compute_server_code_mtime()` (`Obs 2034`, `LCD-2`)**: In `scripts/agy_quota.py`, add `_SIBLING_MOD_LOCK = threading.RLock()`, `_SIBLING_MOD_CACHE`, and `_load_sibling_module(mod_name, candidates, *, register_sys_modules=True)` restricted strictly to stateless/disk-backed helpers (`refresh_session`, `agy_profile_pool`, `_process_safety`), compiling fresh `resolved_cand.read_bytes()` source (bypassing stale 1-second `__pycache__/*.pyc` bytecode on same-second same-size edits) and binding `sys.modules[mod_name] = mod` transactionally with rollback on `BaseException` (preserving Python 3.9 `@dataclass` + `from __future__ import annotations` compatibility on `agy_profile_pool.QuotaVerdict`). Add `_WATCHED_SIBLING_PATHS` and `compute_server_code_mtime() -> int` (`blake2b(digest_size=6)` positive 48-bit `int`), keeping `SERVER_STARTUP_MTIME` and `/api/status` `server_code_mtime` integer-compatible.

## Files

Allowed files:
- `skills/doc_quality_check/resources/scripts/check_document.py`
- `scripts/agy_quota.py`
- `tests/test_asdl_check_document_and_quota_reload_integration.py` (new)

Read-only context:
- `.devtool/epic/account_safety_doc_linter_and_shared_contracts/account_safety_doc_linter_and_shared_contracts.md`
- `.devtool/epic/account_safety_doc_linter_and_shared_contracts/bdd_scenarios.md`
- `skills/doc_quality_check/resources/scripts/test_check_document.py`
- `skills/check-tasks/resources/scripts/check_tasks.py`
- `tests/test_agy_quota.py`
- `tests/test_check_quota_dynamic_provider_tiers.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Keying `_TRACKED_INDEX_CACHE` on `(resolved_root, idx_mtime_ns, idx_size)` via `git rev-parse --git-path index` (`LCD-2`, Guardrail #1) preserves `O(1)` git subprocess batching across large doc sweeps while eliminating stale cache hits when tests run `git add` in-process.
- Compiling `resolved_cand.read_bytes()` directly and binding `sys.modules[mod_name] = mod` transactionally inside `_SIBLING_MOD_LOCK` with rollback on `BaseException` ensures same-second, same-byte-length edits bypass stale `.pyc` bytecode caches, Python 3.9 `@dataclass` + postponed annotations (`agy_profile_pool.QuotaVerdict`) cold-load cleanly, and `SyntaxError` or runtime load errors never corrupt `_SIBLING_MOD_CACHE` or `sys.modules`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/doc_quality_check/resources/scripts/check_document.py` (`395` lines): `strip_code` (`L46-L60`), `check_file` (`L68-L182`), `spec_sections` (`L185-L212`), `heading_structure` (`L263-L273`), `main` (`L350-L395`), and new `_iter_fence_states`, `_resolve_local_link_target`, `_GIT_INDEX_PATH_CACHE`, `_TRACKED_INDEX_CACHE`, and `_is_git_tracked_or_staged`.
  - `scripts/agy_quota.py` (`6734` lines): `SERVER_STARTUP_MTIME` (`L41-L45`), `_load_refresh_session_module` (`L67-L89`), `_sync_pool_quota_cache` (`L4490-L4508`), `_check_and_schedule_hot_reload` (`L5583-L5596`), `_is_protected_quota_pid` (`L6245-L6262`), `start_server_daemon` (`L6335-L6345`), and new `_SIBLING_MOD_LOCK`, `_SIBLING_MOD_CACHE`, `_WATCHED_SIBLING_PATHS`, `_load_sibling_module`, and `compute_server_code_mtime`.
- **Downstream Callers**: `skills/doc_quality_check/resources/scripts/test_check_document.py`, `tests/test_dtrp_spec_sections_integration.py`, `tests/test_ohk_python_env_and_doc_refusal.py`, `tests/test_agy_quota.py`, `tests/test_check_quota_dynamic_provider_tiers.py`, `tests/test_rsdh_quota_modal_stack.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 95% line and branch coverage on `_iter_fence_states`, `_resolve_local_link_target`, `_is_git_tracked_or_staged`, `stateDiagram-v2` transition lint, `_load_sibling_module`, and `compute_server_code_mtime`.

### BDD SCENARIOS

Covers: ASDL-HP-02, ASDL-EC-02, ASDL-ST-02, ASDL-AR-02, ASDL-FR-02

```gherkin
Scenario: [ASDL-HP-02] [Tier C - Integration] check_document resolves local file:/// URIs with fragments, ignores headings inside CommonMark fenced blocks, and narrows plan-task ToC checks to numbered tasks
Given a temporary Markdown document linking to an existing target via "file:///<tmp_target_with_spaces>#L10-L20", embedding "## Fenced H2" and "### Task 9: Fenced Task" inside triple-backtick, quadruple-backtick, and tilde ("~~~") code blocks, and containing unfenced prose heading "### Task Contract Additions" alongside numbered "### Task 1: Implement Parser" (with only "## Overview" and "### Task 1: Implement Parser" listed in "## Table of Contents")
When "check_document.check_file(doc_path, require_toc=True)" and "check_document.heading_structure(doc_path)" execute
Then "check_file()" returns 0 findings (resolving the percent-encoded "file:///" URI, ignoring all fenced headings, and accepting unlisted prose "### Task Contract Additions"), while removing "### Task 1: Implement Parser" from the ToC produces a "plan task missing from Table of Contents: Task 1: Implement Parser" finding

Scenario: [ASDL-EC-02] [Tier C - Integration] check_document stateDiagram-v2 transition lexer lint flags post-colon semicolons, double hyphens, and arrows while passing state alias declarations and notes
Given a Markdown document containing a "stateDiagram-v2" Mermaid block with valid lines ("state \"Sync: A --> B; retry -- fast\" as Syncing", "note right of Syncing: A --> B; ok", "Idle --> Syncing : start_job") and three invalid transition lines ("Syncing --> Failed : timeout; retry", "Syncing --> Done : step1 -> step2", "Failed --> Idle : backoff -- reset")
When "check_document.check_file(doc_path)" executes
Then "check_file()" emits zero findings for the "state ... as Syncing" declaration, the "note right of" line, and "Idle --> Syncing : start_job", and emits exactly 3 transition-label findings identifying "';'", "'->'", and "'--'" on the three invalid transition lines

Scenario: [ASDL-ST-02] [Tier C - Integration] check_document --check-tracked-links rejects untracked targets and invalidates _TRACKED_INDEX_CACHE immediately in-process when git add updates the index
Given a temporary git repository accessed via a symlinked parent directory containing committed "docs/spec.md" linking to a newly written untracked file "docs/diagram.mmd" (both via relative link and "file:///")
When "check_document.check_file(spec_md, check_tracked_links=True)" runs in-process before "git add docs/diagram.mmd", then "git add docs/diagram.mmd" stages the target without committing, and "check_document.check_file(spec_md, check_tracked_links=True)" runs a second time in the same Python process across multiple documents sharing the repository
Then the pre-"git add" call reports "link target is untracked and will not exist in a worktree" for "docs/diagram.mmd", the post-"git add" call detects the updated "<git_dir>/index" "(st_mtime_ns, st_size)" key and returns 0 findings, and checking additional documents at the same index state reuses "_TRACKED_INDEX_CACHE" with 0 extra "git ls-files" subprocesses

Scenario: [ASDL-AR-02] [Tier C - Integration] agy_quota _load_sibling_module cold-loads Python 3.9 postponed-annotation dataclasses, bypasses stale same-second same-size .pyc bytecode under concurrent threads, and updates compute_server_code_mtime
Given the repository's real "scripts/agy_profile_pool.py" ("from __future__ import annotations" + "@dataclass QuotaVerdict") and a temporary stateless helper module with pre-compiled "__pycache__/*.pyc" bytecode wired into "agy_quota._load_sibling_module()" and "agy_quota._WATCHED_SIBLING_PATHS"
When "_load_sibling_module()" cold-loads "agy_profile_pool" when absent from "sys.modules", and 8 worker threads concurrently invoke "_load_sibling_module()" while the temporary helper is rewritten within the same wall-clock second with an identical byte size ("VERSION_TAG = 'v1'" -> "VERSION_TAG = 'v2'", bumping "st_mtime_ns" by "+1000" ns within the same integer second)
Then cold-loading real "agy_profile_pool.py" succeeds with "QuotaVerdict" intact, zero threads observe a partially initialized module, post-update calls immediately return "mod.VERSION_TAG == 'v2'" (ignoring stale 1-second ".pyc" bytecode), and "compute_server_code_mtime()" returns a changed positive integer fingerprint

Scenario: [ASDL-FR-02] [Tier C - Integration] check_document handles invalid file:// hosts and non-git --check-tracked-links safely, and agy_quota _load_sibling_module rolls back sys.modules and preserves cached modules on SyntaxError or runtime failure with pre-existing .pyc
Given a non-git scratch directory containing a Markdown doc with broken "file://remote.example.com/etc/passwd" and "file:///nonexistent_asdl_target_999.md" links, plus an already-cached sibling helper module in "agy_quota._SIBLING_MOD_CACHE" (with pre-existing "__pycache__/*.pyc" bytecode) whose file on disk is overwritten first with invalid syntax ("def broken(:\n") and next with a runtime load failure ("raise RuntimeError('boom')\n")
When "check_document.check_file(doc_path, check_tracked_links=True)" executes in the non-git directory and "agy_quota._load_sibling_module()" attempts to reload both broken versions
Then "check_file()" reports "link does not resolve" on both invalid "file://" URIs without crashing on the non-git "--check-tracked-links" probe, and "_load_sibling_module()" raises "SyntaxError" and "RuntimeError" respectively (never masking broken source with stale ".pyc" bytecode) while rolling back "sys.modules" and keeping the previously cached valid module intact in "_SIBLING_MOD_CACHE" and "sys.modules"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_asdl_check_document_and_quota_reload_integration.py::test_asdl_hp_02_file_uri_commonmark_fences_and_numbered_task_toc` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_asdl_check_document_and_quota_reload_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/doc_quality_check/resources/scripts/test_check_document.py tests/test_dtrp_spec_sections_integration.py tests/test_ohk_python_env_and_doc_refusal.py tests/test_agy_quota.py tests/test_check_quota_dynamic_provider_tiers.py tests/test_rsdh_quota_modal_stack.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/doc_quality_check/resources/scripts/check_document.py scripts/agy_quota.py tests/test_asdl_check_document_and_quota_reload_integration.py && ruff format --check tests/test_asdl_check_document_and_quota_reload_integration.py && mypy skills/doc_quality_check/resources/scripts/check_document.py scripts/agy_quota.py tests/test_asdl_check_document_and_quota_reload_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/asdl-task-02.xml tests/test_asdl_check_document_and_quota_reload_integration.py` | exit 0; results build/test-results/asdl-task-02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/doc_quality_check/resources/scripts/check_document.py`, `L46-L212`, `L263-L273`, `L350-L395`, `LCD-2`, Guardrail #1)**:
  - Add `_iter_fence_states(raw_lines: list[str]) -> tuple[list[tuple[int, str]], bool]`: match opening fence `` r"^ {0,3}(`{3,}|~{3,})(.*)$" `` (requiring `chr(96) not in group(2)` for backtick fences) and closing fence `` r"^ {0,3}(`{3,}|~{3,})\s*$" `` (`group(1)[0] == open_fence[0] and len(group(1)) >= len(open_fence)`). Use `_iter_fence_states` across `strip_code`, unclosed-fence checks (`L80-L82`), `headings` (`L154`), `require_toc` (`L168-L170`), and `heading_structure` (`L265-L270`).
  - Under `if require_toc:` (`L169`), match plan tasks with `re.match(r"^###\s+Task\s+\d+\b", ln)`.
  - Inside `stateDiagram-v2` fenced blocks (`L85-L141`), skip `%%` comments, `re.match(r"^note\s+(?:left|right)\s+of\b", stripped, re.IGNORECASE)`, and `re.match(r'^state\s+(?:"[^"]*"|\S+)(?:\s+as\s+\w+)?\b', stripped)`; on `m = re.match(r"^.+?-->.+?:\s*(.+)$", stripped)`, detect `;`, `->` (including `-->`), and `--` (checked after stripping `-->` and `->` occurrences so arrows do not double-report `--`) and emit `(path, i, f"invalid token(s) {', '.join(bad_tokens)} in Mermaid stateDiagram-v2 transition label: {stripped} (avoid ';', '--', and '->' after ':')")`.
  - Add `_resolve_local_link_target(doc_path: pathlib.Path, link: str) -> tuple[pathlib.Path | None, str | None, pathlib.Path | None]` (or 2-tuple + lexical helper): exempt `("http://", "https://", "mailto:", "conversation://")` and `"<" in link`; for `file://`, parse via `urllib.parse.urlparse(link)`, reject `parsed.netloc not in ("", "localhost") or not parsed.path`, decode `pathlib.Path(urllib.parse.unquote(parsed.path))`, and verify `target.exists()`.
  - Add `--check-tracked-links` (`check_file(path, *, require_toc=False, require_spec_sections=False, check_tracked_links=False)`): resolve `resolved_root = pathlib.Path(top).resolve()` via `git -C <doc_path.parent.resolve()> rev-parse --show-toplevel` (return cleanly when outside git); cache `<git_dir>/index` per `resolved_root` via `git -C <resolved_root> rev-parse --git-path index` (`_GIT_INDEX_PATH_CACHE`), stat `(idx_mtime_ns, idx_size)` (`(-1, -1)` if absent), and populate `_TRACKED_INDEX_CACHE[(resolved_root, idx_mtime_ns, idx_size)]` via one `git -C <resolved_root> ls-files -z` call. Canonicalize `resolved_target = target.resolve()` (and preserve lexical repo-relative check for git-tracked symlinks) before checking membership; emit `"link target is untracked and will not exist in a worktree: {link}"` when untracked.
- **Source (`scripts/agy_quota.py`, `L41-L45`, `L67-L89`, `L4490-L4508`, `L5583-L5596`, `L6245-L6262`, `L6335-L6345`, `LCD-2`)**:
  - Add `_SIBLING_MOD_LOCK = threading.RLock()` and `_SIBLING_MOD_CACHE: dict[str, tuple[tuple[str, int, int], Any]] = {}`.
  - Implement `_load_sibling_module(mod_name: str, candidates: Sequence[Path], *, register_sys_modules: bool = True) -> Any` restricted strictly to stateless/disk-backed helper modules (`refresh_session`, `agy_profile_pool`, `_process_safety`): read fresh bytes via `source_bytes = resolved_cand.read_bytes()` and compile `code_obj = compile(source_bytes, str(resolved_cand), "exec")` (bypassing `__pycache__/*.pyc` 1-second timestamp/size caches); inside `_SIBLING_MOD_LOCK`, save `had_prev = mod_name in sys.modules` and `prev_mod = sys.modules.get(mod_name)`, create `mod = types.ModuleType(mod_name)` (`__file__ = str(resolved_cand)`, `__package__ = ""`, `__loader__ = None`), set `sys.modules[mod_name] = mod` during `exec(code_obj, mod.__dict__)` (so Python 3.9 `@dataclass` + `from __future__ import annotations` resolves `sys.modules[cls.__module__]`), roll back `sys.modules[mod_name]` to `prev_mod` (or `pop`) without updating `_SIBLING_MOD_CACHE` inside `except BaseException:`, and publish `_SIBLING_MOD_CACHE[mod_name] = (sig, mod)` on success (restoring `prev_mod` only if `not register_sys_modules`). Route `_load_refresh_session_module()`, `_sync_pool_quota_cache()` (`agy_profile_pool`), and `_is_protected_quota_pid()` (`_process_safety`) through `_load_sibling_module`.
  - Define `_WATCHED_SIBLING_PATHS` (`agy_quota.py`, `agy_profile_pool.py`, `_process_safety.py`, `persona_config.py`, `personas.default.json`, `skills/refresh-session/resources/scripts/refresh_session.py`) and `compute_server_code_mtime() -> int` (`int.from_bytes(hashlib.blake2b(..., digest_size=6).digest(), "big") or 1`), initializing `SERVER_STARTUP_MTIME: int = compute_server_code_mtime()` and comparing `compute_server_code_mtime()` in `_check_and_schedule_hot_reload()` (respecting tests that monkeypatch `SERVER_STARTUP_MTIME = 1`) and `start_server_daemon()`.

## Definition of Done

- [x] `check_document.py` uses CommonMark `_iter_fence_states`, narrows plan-task ToC checks to `^###\s+Task\s+\d+\b`, lints `stateDiagram-v2` transition labels while skipping `state` declarations and notes, and resolves `file:///` URIs (V2, V3) — exit 0, 11 passed (V2) / 112 passed (V3)
- [x] `check_document.py --check-tracked-links` rejects links to untracked files, caches `git ls-files -z` in `O(1)` keyed by `(resolved_root, idx_mtime_ns, idx_size)` via `git rev-parse --git-path index`, and observes `git add` updates immediately in-process (V2, V3) — exit 0, 11 passed (V2) / 112 passed (V3)
- [x] `scripts/agy_quota.py` cold-loads Python 3.9 postponed-annotation dataclasses (`agy_profile_pool.QuotaVerdict`), bypasses stale same-second same-size `.pyc` bytecode on `(resolved_path, st_mtime_ns, st_size)` changes, rolls back `sys.modules` and preserves cached modules on `SyntaxError` or runtime errors, and updates integer `compute_server_code_mtime()` (V2, V3) — exit 0, 11 passed (V2) / 112 passed (V3)
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (V4) — exit 0, 3 source files clean
- [x] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/asdl-task-02.xml` (V5) — exit 0, 11 passed, JUnit XML written

## Dependencies & Blockers

- Blocked by: None (Wave 1).

## References & Rollback

- Reference HLD: [account_safety_doc_linter_and_shared_contracts.md](../../epic/account_safety_doc_linter_and_shared_contracts/account_safety_doc_linter_and_shared_contracts.md)
- Rollback: Revert `skills/doc_quality_check/resources/scripts/check_document.py` and `scripts/agy_quota.py`; delete `tests/test_asdl_check_document_and_quota_reload_integration.py`.
