"""Tier C integration tests for Task 02: check_document hardening and agy_quota sibling hot-reload.

Covers BDD Scenarios:
- ASDL-HP-02: check_document resolves local file:/// URIs with fragments, ignores headings
  inside CommonMark fenced blocks, and narrows plan-task ToC checks to numbered tasks
- ASDL-EC-02: check_document stateDiagram-v2 transition lexer lint flags post-colon
  semicolons, double hyphens, and arrows while passing state alias declarations and notes
- ASDL-ST-02: check_document --check-tracked-links rejects untracked targets and invalidates
  _TRACKED_INDEX_CACHE immediately in-process when git add updates the index
- ASDL-AR-02: agy_quota _load_sibling_module cold-loads Python 3.9 postponed-annotation
  dataclasses, bypasses stale same-second same-size .pyc bytecode under concurrent threads,
  and updates compute_server_code_mtime
- ASDL-FR-02: check_document handles invalid file:// hosts and non-git --check-tracked-links
  safely, and agy_quota _load_sibling_module rolls back sys.modules and preserves cached
  modules on SyntaxError or runtime failure with pre-existing .pyc
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import dataclasses
import importlib.util
import os
from pathlib import Path
import py_compile
import subprocess
import sys
import threading
import time
from typing import Any
import urllib.parse

import pytest  # type: ignore[import-not-found]

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
CHECK_DOCUMENT_PATH = (
    REPO_ROOT
    / "skills"
    / "doc_quality_check"
    / "resources"
    / "scripts"
    / "check_document.py"
)


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


check_document = _load_module("asdl_test_check_document", CHECK_DOCUMENT_PATH)

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import agy_quota  # type: ignore[import-not-found]  # noqa: E402


def _isolated_git_env() -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    return env


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        env=_isolated_git_env(),
        capture_output=True,
        text=True,
        check=True,
    )


def _init_git_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "asdl-test@example.com")
    _git(repo, "config", "user.name", "ASDL Test")


def _write_atomic_with_ns(target: Path, content: str, mtime_ns: int) -> None:
    tmp_file = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    tmp_file.write_text(content, encoding="utf-8")
    os.utime(tmp_file, ns=(mtime_ns, mtime_ns))
    os.replace(tmp_file, target)


def test_asdl_hp_02_file_uri_commonmark_fences_and_numbered_task_toc(
    tmp_path: Path,
) -> None:
    """[ASDL-HP-02] [Tier C - Integration] check_document resolves local file:/// URIs with fragments, ignores headings inside CommonMark fenced blocks, and narrows plan-task ToC checks to numbered tasks."""
    target_dir = tmp_path / "dir with spaces"
    target_dir.mkdir(parents=True)
    target_file = target_dir / "linked spec.md"
    target_file.write_text("# Target\n\nBody.\n", encoding="utf-8")
    encoded_target = urllib.parse.quote(str(target_file.resolve()))
    file_uri = f"file://{encoded_target}#L10-L20"

    doc_body_template = (
        "# Architecture Plan\n\n"
        "## Table of Contents\n\n"
        "{toc_entries}"
        "## Overview\n\n"
        f"See [target spec]({file_uri}) and [remote](https://example.com) "
        "and [conv](conversation://abc-123) and [placeholder](<path>).\n\n"
        "```markdown\n"
        "## Fenced H2\n"
        "### Task 9: Fenced Task\n"
        "```\n\n"
        "````markdown\n"
        "```text\n"
        "## Fenced H2\n"
        "```\n"
        "### Task 9: Fenced Task\n"
        "````\n\n"
        "~~~markdown\n"
        "```\n"
        "## Fenced H2\n"
        "### Task 9: Fenced Task\n"
        "```\n"
        "~~~\n\n"
        "### Task Contract Additions\n\n"
        "Prose subsection that should not require a ToC entry.\n\n"
        "### Task 1: Implement Parser\n\n"
        "Numbered plan task that must stay linked in the ToC.\n"
    )

    doc_path = tmp_path / "plan.md"
    full_toc = (
        "- [Overview](#overview)\n"
        "- [Task 1: Implement Parser](#task-1-implement-parser)\n\n"
    )
    doc_path.write_text(
        doc_body_template.format(toc_entries=full_toc),
        encoding="utf-8",
    )

    findings = check_document.check_file(doc_path, require_toc=True)
    assert findings == [], f"Expected 0 findings, got: {findings}"

    structure = check_document.heading_structure(doc_path)
    assert structure == [1, 2, 2, 3, 3]

    # Removing the numbered task from the ToC must emit a ToC finding for Task 1,
    # while still accepting the unlisted prose heading "### Task Contract Additions".
    partial_toc = "- [Overview](#overview)\n\n"
    doc_path.write_text(
        doc_body_template.format(toc_entries=partial_toc),
        encoding="utf-8",
    )
    missing_findings = check_document.check_file(doc_path, require_toc=True)
    messages = [msg for _, _, msg in missing_findings]
    assert len(messages) == 1, f"Expected exactly 1 finding, got: {messages}"
    assert "### Task 1: Implement Parser" in messages[0]
    assert "table of contents" in messages[0].lower()
    assert not any("Task Contract Additions" in m for m in messages)
    assert not any("Fenced" in m for m in messages)


def test_asdl_ec_02_state_diagram_v2_transition_lexer_lint(tmp_path: Path) -> None:
    """[ASDL-EC-02] [Tier C - Integration] check_document stateDiagram-v2 transition lexer lint flags post-colon semicolons, double hyphens, and arrows while passing state alias declarations and notes."""
    doc_path = tmp_path / "state_machine.md"
    doc_path.write_text(
        "# State Machine\n\n"
        "```mermaid\n"
        "stateDiagram-v2\n"
        "    %% comment: A --> B : ignored; arrow -> dash --\n"
        '    state "Sync: A --> B; retry -- fast" as Syncing\n'
        "    note right of Syncing: A --> B; ok\n"
        "    Idle --> Syncing : start_job\n"
        "    Syncing --> Failed : timeout; retry\n"
        "    Syncing --> Done : step1 -> step2\n"
        "    Failed --> Idle : backoff -- reset\n"
        "```\n",
        encoding="utf-8",
    )

    findings = check_document.check_file(doc_path)
    messages = [msg for _, _, msg in findings]

    assert len(findings) == 3, f"Expected exactly 3 findings, got: {findings}"
    assert not any('state "Sync:' in m for m in messages)
    assert not any("note right of" in m for m in messages)
    assert not any("start_job" in m for m in messages)

    assert "';'" in messages[0].split("(avoid")[0] and "timeout; retry" in messages[0]
    assert "'->'" in messages[1].split("(avoid")[0] and "step1 -> step2" in messages[1]
    assert "'--'" not in messages[1].split("(avoid")[0]
    assert (
        "'--'" in messages[2].split("(avoid")[0] and "backoff -- reset" in messages[2]
    )


@pytest.mark.parametrize(
    ("diagram_line", "expected_tokens"),
    [
        pytest.param(
            'state "Quoted: A --> B; x -- y"',
            [],
            id="quoted-state-without-alias-skipped",
        ),
        pytest.param(
            "note left of Idle: A --> B; retry -- ok",
            [],
            id="note-left-of-skipped",
        ),
        pytest.param(
            "Syncing --> Done : step1 --> step2",
            ["'->'"],
            id="long-arrow-does-not-double-report-double-hyphen",
        ),
        pytest.param(
            "state --> Next : bad; token",
            ["';'"],
            id="transition-from-state-named-state-still-linted",
        ),
        pytest.param(
            "A --> B : one; two -> three -- four",
            ["';'", "'->'", "'--'"],
            id="all-three-invalid-tokens-reported-together",
        ),
    ],
)
def test_asdl_ec_02_state_diagram_v2_transition_edge_cases(
    tmp_path: Path, diagram_line: str, expected_tokens: list[str]
) -> None:
    """[ASDL-EC-02] Parametrized boundary checks for stateDiagram-v2 transition linting."""
    doc_path = tmp_path / "edge.md"
    doc_path.write_text(
        f"# Edge\n\n```mermaid\nstateDiagram-v2\n    {diagram_line}\n```\n",
        encoding="utf-8",
    )

    findings = check_document.check_file(doc_path)
    if not expected_tokens:
        assert findings == []
    else:
        assert len(findings) == 1
        msg = findings[0][2]
        for token in expected_tokens:
            assert token in msg
        if "'--'" not in expected_tokens:
            assert "'--'" not in msg.split("(avoid")[0]


def test_asdl_st_02_tracked_links_and_git_index_cache_invalidation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[ASDL-ST-02] [Tier C - Integration] check_document --check-tracked-links rejects untracked targets and invalidates _TRACKED_INDEX_CACHE immediately in-process when git add updates the index."""
    real_repo = tmp_path / "real_repo"
    _init_git_repo(real_repo)

    docs_dir = real_repo / "docs"
    docs_dir.mkdir(parents=True)

    symlink_repo = tmp_path / "symlink_repo"
    symlink_repo.symlink_to(real_repo)

    diagram_via_symlink = symlink_repo / "docs" / "diagram.mmd"
    diagram_file_uri = f"file://{urllib.parse.quote(str(diagram_via_symlink))}#L1-L5"

    spec_md = docs_dir / "spec.md"
    spec_md.write_text(
        "# Spec\n\n"
        "See [relative diagram](diagram.mmd) and "
        f"[uri diagram]({diagram_file_uri}).\n",
        encoding="utf-8",
    )
    extra_md = docs_dir / "extra.md"
    extra_md.write_text(
        "# Extra\n\nSee [diagram](diagram.mmd) and [spec](spec.md).\n",
        encoding="utf-8",
    )
    _git(real_repo, "add", "docs/spec.md", "docs/extra.md")
    _git(real_repo, "commit", "-q", "-m", "Commit docs without diagram")

    # Write newly created untracked target file
    diagram_path = docs_dir / "diagram.mmd"
    diagram_path.write_text("flowchart TD\n    A --> B\n", encoding="utf-8")

    # Isolate module-level caches for deterministic subprocess accounting
    monkeypatch.setattr(check_document, "_GIT_INDEX_PATH_CACHE", {})
    monkeypatch.setattr(check_document, "_TRACKED_INDEX_CACHE", {})

    spec_via_symlink = symlink_repo / "docs" / "spec.md"
    extra_via_symlink = symlink_repo / "docs" / "extra.md"

    # 1. Pre-git-add: both relative and file:/// links fail tracked-link enforcement
    pre_findings = check_document.check_file(spec_via_symlink, check_tracked_links=True)
    pre_msgs = [msg for _, _, msg in pre_findings]
    assert len(pre_findings) == 2, f"Expected 2 untracked findings, got: {pre_findings}"
    assert all(
        "link target is untracked and will not exist in a worktree" in m
        for m in pre_msgs
    )
    assert any("diagram.mmd" in m for m in pre_msgs)
    assert any("file://" in m for m in pre_msgs)

    # 2. Stage docs/diagram.mmd without committing; same process must immediately observe it
    _git(real_repo, "add", "docs/diagram.mmd")
    post_findings = check_document.check_file(
        spec_via_symlink, check_tracked_links=True
    )
    assert post_findings == [], (
        f"Expected 0 findings after git add, got: {post_findings}"
    )

    # 3. Checking additional documents at the same index state must reuse _TRACKED_INDEX_CACHE
    #    with 0 extra `git ls-files` subprocess invocations
    ls_files_calls: list[list[str]] = []
    real_subproc_run = check_document.subprocess.run

    def _counting_run(cmd: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(cmd, (list, tuple)) and "ls-files" in cmd:
            ls_files_calls.append(list(cmd))
        return real_subproc_run(cmd, *args, **kwargs)

    monkeypatch.setattr(check_document.subprocess, "run", _counting_run)

    extra_findings = check_document.check_file(
        extra_via_symlink, check_tracked_links=True
    )
    repeat_findings = check_document.check_file(
        spec_via_symlink, check_tracked_links=True
    )
    assert extra_findings == []
    assert repeat_findings == []
    assert ls_files_calls == [], (
        f"Expected 0 extra git ls-files calls on cache hit, got: {ls_files_calls}"
    )


def test_asdl_ar_02_quota_sibling_reload_dataclass_pyc_bypass_and_concurrency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[ASDL-AR-02] [Tier C - Integration] agy_quota _load_sibling_module cold-loads Python 3.9 postponed-annotation dataclasses, bypasses stale same-second same-size .pyc bytecode under concurrent threads, and updates compute_server_code_mtime."""
    # 1. Cold-load real scripts/agy_profile_pool.py when absent from sys.modules
    pool_path = SCRIPTS_DIR / "agy_profile_pool.py"
    assert pool_path.is_file()

    saved_pool_sys = sys.modules.pop("agy_profile_pool", None)
    monkeypatch.setattr(agy_quota, "_SIBLING_MOD_CACHE", {})
    try:
        pool_mod = agy_quota._load_sibling_module("agy_profile_pool", (pool_path,))
        assert pool_mod is not None
        assert sys.modules.get("agy_profile_pool") is pool_mod
        verdict_cls = getattr(pool_mod, "QuotaVerdict", None)
        assert verdict_cls is not None
        assert dataclasses.is_dataclass(verdict_cls)
        field_names = {f.name for f in dataclasses.fields(verdict_cls)}
        assert "eligible" in field_names or len(field_names) > 0
    finally:
        if saved_pool_sys is not None:
            sys.modules["agy_profile_pool"] = saved_pool_sys
        else:
            sys.modules.pop("agy_profile_pool", None)

    # 2. Temporary stateless helper with pre-compiled __pycache__/*.pyc bytecode
    mod_name = "asdl_test_stateless_helper_ar02"
    helper_path = tmp_path / f"{mod_name}.py"
    v1_src = "VERSION_TAG = 'v1'\n"
    v2_src = "VERSION_TAG = 'v2'\n"
    assert len(v1_src.encode("utf-8")) == len(v2_src.encode("utf-8"))

    # Anchor timestamp early inside the current integer second so +1000ns stays in
    # the exact same wall-clock integer second (triggering stale .pyc in importlib).
    base_ns = int(time.time()) * 1_000_000_000 + 100_000
    _write_atomic_with_ns(helper_path, v1_src, base_ns)
    compiled_pyc = py_compile.compile(str(helper_path), doraise=True)
    assert isinstance(compiled_pyc, str) and Path(compiled_pyc).is_file()

    monkeypatch.setattr(
        agy_quota,
        "_WATCHED_SIBLING_PATHS",
        (*agy_quota._WATCHED_SIBLING_PATHS, helper_path),
    )

    try:
        mtime_before = agy_quota.compute_server_code_mtime()
        assert isinstance(mtime_before, int) and mtime_before > 0

        initial_mod = agy_quota._load_sibling_module(mod_name, (helper_path,))
        assert initial_mod is not None
        assert initial_mod.VERSION_TAG == "v1"

        # Launch 8 concurrent worker threads while rewriting v1 -> v2 in the same integer second
        start_barrier = threading.Barrier(9)
        observed_tags: list[str] = []
        observed_errors: list[BaseException] = []
        results_lock = threading.Lock()

        def _worker() -> None:
            try:
                start_barrier.wait(timeout=5)
                for _ in range(25):
                    loaded = agy_quota._load_sibling_module(mod_name, (helper_path,))
                    tag = loaded.VERSION_TAG
                    with results_lock:
                        observed_tags.append(tag)
            except BaseException as exc:  # noqa: BLE001
                with results_lock:
                    observed_errors.append(exc)

        with ThreadPoolExecutor(max_workers=8) as executor:
            futures = [executor.submit(_worker) for _ in range(8)]
            start_barrier.wait(timeout=5)
            # Atomic same-second, same-byte-length rewrite (+1000 ns)
            bumped_ns = base_ns + 1_000
            assert bumped_ns // 1_000_000_000 == base_ns // 1_000_000_000
            _write_atomic_with_ns(helper_path, v2_src, bumped_ns)
            for fut in futures:
                fut.result(timeout=10)

        assert observed_errors == [], f"Concurrent reload errors: {observed_errors}"
        assert len(observed_tags) == 8 * 25
        assert set(observed_tags).issubset({"v1", "v2"})

        post_mod = agy_quota._load_sibling_module(mod_name, (helper_path,))
        assert post_mod is not None
        assert post_mod.VERSION_TAG == "v2"
        assert sys.modules.get(mod_name) is post_mod

        mtime_after = agy_quota.compute_server_code_mtime()
        assert isinstance(mtime_after, int) and mtime_after > 0
        assert mtime_after != mtime_before
    finally:
        sys.modules.pop(mod_name, None)


def test_asdl_fr_02_invalid_file_uri_nongit_tracked_and_sibling_rollback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[ASDL-FR-02] [Tier C - Integration] check_document handles invalid file:// hosts and non-git --check-tracked-links safely, and agy_quota _load_sibling_module rolls back sys.modules and preserves cached modules on SyntaxError or runtime failure with pre-existing .pyc."""
    # 1. Non-git scratch directory with invalid file:// URIs + --check-tracked-links
    scratch_doc = tmp_path / "broken_links.md"
    scratch_doc.write_text(
        "# Broken Links\n\n"
        "- [remote host](file://remote.example.com/etc/passwd)\n"
        "- [missing file](file:///nonexistent_asdl_target_999.md)\n",
        encoding="utf-8",
    )

    findings = check_document.check_file(scratch_doc, check_tracked_links=True)
    messages = [msg for _, _, msg in findings]
    assert len(findings) == 2, f"Expected 2 unresolved link findings, got: {findings}"
    assert any(
        "link does not resolve" in m and "file://remote.example.com/etc/passwd" in m
        for m in messages
    )
    assert any(
        "link does not resolve" in m and "file:///nonexistent_asdl_target_999.md" in m
        for m in messages
    )

    # 2. Sibling reload rollback on SyntaxError and RuntimeError with pre-existing .pyc
    mod_name = "asdl_test_rollback_helper_fr02"
    helper_path = tmp_path / f"{mod_name}.py"
    valid_src = "STATUS = 'healthy'\n"
    base_ns = int(time.time()) * 1_000_000_000 + 200_000
    _write_atomic_with_ns(helper_path, valid_src, base_ns)
    compiled_pyc = py_compile.compile(str(helper_path), doraise=True)
    assert isinstance(compiled_pyc, str) and Path(compiled_pyc).is_file()

    monkeypatch.setattr(agy_quota, "_SIBLING_MOD_CACHE", {})
    try:
        valid_mod = agy_quota._load_sibling_module(mod_name, (helper_path,))
        assert valid_mod is not None
        assert valid_mod.STATUS == "healthy"
        assert sys.modules.get(mod_name) is valid_mod

        # Overwrite with SyntaxError within the same integer second (stale .pyc still exists)
        _write_atomic_with_ns(helper_path, "def broken(:\n", base_ns + 1_000)
        with pytest.raises(SyntaxError):
            agy_quota._load_sibling_module(mod_name, (helper_path,))
        assert sys.modules.get(mod_name) is valid_mod
        assert agy_quota._SIBLING_MOD_CACHE[mod_name][1] is valid_mod

        # Overwrite with RuntimeError during module execution
        _write_atomic_with_ns(
            helper_path, "raise RuntimeError('boom')\n", base_ns + 2_000
        )
        with pytest.raises(RuntimeError, match="boom"):
            agy_quota._load_sibling_module(mod_name, (helper_path,))
        assert sys.modules.get(mod_name) is valid_mod
        assert agy_quota._SIBLING_MOD_CACHE[mod_name][1] is valid_mod

        # Also verify cold-load failure leaves sys.modules and _SIBLING_MOD_CACHE clean
        cold_name = "asdl_test_cold_fail_fr02"
        cold_path = tmp_path / f"{cold_name}.py"
        cold_path.write_text("raise RuntimeError('cold_boom')\n", encoding="utf-8")
        with pytest.raises(RuntimeError, match="cold_boom"):
            agy_quota._load_sibling_module(cold_name, (cold_path,))
        assert cold_name not in sys.modules
        assert cold_name not in agy_quota._SIBLING_MOD_CACHE
    finally:
        sys.modules.pop(mod_name, None)
        sys.modules.pop("asdl_test_cold_fail_fr02", None)


def test_asdl_task02_additional_fence_tracked_and_cli_branches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Additional branch checks for unclosed fences, tracked symlinks, directories, CLI flags, and register_sys_modules=False."""
    # Unclosed fence check
    unclosed_doc = tmp_path / "unclosed.md"
    unclosed_doc.write_text("# Doc\n\n```python\nprint(1)\n", encoding="utf-8")
    unclosed_findings = check_document.check_file(unclosed_doc)
    assert any("unbalanced code fences" in msg for _, _, msg in unclosed_findings)

    # Tracked directory link, tracked symlink leaf, outside-repo link, and CLI --check-tracked-links
    repo = tmp_path / "cli_repo"
    _init_git_repo(repo)
    outside = tmp_path / "outside.md"
    outside.write_text("# Outside\n", encoding="utf-8")

    (repo / "sub").mkdir()
    (repo / "sub" / "child.md").write_text("# Child\n", encoding="utf-8")
    tracked_symlink = repo / "tracked_alias.md"
    tracked_symlink.symlink_to(outside)
    doc = repo / "README.md"
    doc.write_text(
        "# Readme\n\n- [dir](sub)\n- [tracked symlink](tracked_alias.md)\n",
        encoding="utf-8",
    )
    _git(repo, "add", "sub/child.md", "tracked_alias.md", "README.md")
    _git(repo, "commit", "-q", "-m", "Initial tracked links")

    proc_ok = subprocess.run(
        [sys.executable, str(CHECK_DOCUMENT_PATH), "--check-tracked-links", str(doc)],
        capture_output=True,
        text=True,
        env=_isolated_git_env(),
        check=False,
    )
    assert proc_ok.returncode == 0, proc_ok.stdout + proc_ok.stderr

    # Link pointing outside the git repo must be rejected by --check-tracked-links
    outside_uri = f"file://{urllib.parse.quote(str(outside.resolve()))}"
    doc.write_text(f"# Readme\n\n- [outside]({outside_uri})\n", encoding="utf-8")
    proc_fail = subprocess.run(
        [sys.executable, str(CHECK_DOCUMENT_PATH), "--check-tracked-links", str(doc)],
        capture_output=True,
        text=True,
        env=_isolated_git_env(),
        check=False,
    )
    assert proc_fail.returncode == 1
    assert (
        "link target is untracked and will not exist in a worktree" in proc_fail.stdout
    )

    # register_sys_modules=False must not leave module registered in sys.modules
    ephem_name = "asdl_test_no_register_helper"
    ephem_path = tmp_path / f"{ephem_name}.py"
    ephem_path.write_text("VALUE = 42\n", encoding="utf-8")
    monkeypatch.setattr(agy_quota, "_SIBLING_MOD_CACHE", {})
    mod = agy_quota._load_sibling_module(
        ephem_name, (ephem_path,), register_sys_modules=False
    )
    assert mod is not None and mod.VALUE == 42
    assert ephem_name not in sys.modules
    # Cached hit on second call with register_sys_modules=False
    mod_again = agy_quota._load_sibling_module(
        ephem_name, (ephem_path,), register_sys_modules=False
    )
    assert mod_again is mod
    assert ephem_name not in sys.modules

    # Missing candidates return None cleanly
    assert (
        agy_quota._load_sibling_module("asdl_missing_mod", (tmp_path / "nope.py",))
        is None
    )

    # Multiline note block in stateDiagram-v2 must be skipped
    multiline_note_doc = tmp_path / "multiline_note.md"
    multiline_note_doc.write_text(
        "# Notes\n\n```mermaid\nstateDiagram-v2\n"
        "    note right of Idle\n"
        "        A --> B : inside; note -> ignored -- ok\n"
        "    end note\n"
        "    Idle --> Active : start\n"
        "```\n",
        encoding="utf-8",
    )
    assert check_document.check_file(multiline_note_doc) == []

    # Verify sibling wrappers route through _load_sibling_module
    loaded_names: list[str] = []
    real_loader = agy_quota._load_sibling_module

    def _spy_loader(name: str, cands: Any, *, register_sys_modules: bool = True) -> Any:
        loaded_names.append(name)
        return real_loader(name, cands, register_sys_modules=register_sys_modules)

    monkeypatch.setattr(agy_quota, "_load_sibling_module", _spy_loader)
    assert agy_quota._load_refresh_session_module() is not None
    assert agy_quota._is_protected_quota_pid(1) is True
    # Exercise _sync_pool_quota_cache routing with isolated REAL_HOME
    monkeypatch.setattr(agy_quota, "REAL_HOME", str(tmp_path))
    agy_quota._sync_pool_quota_cache("demo_prof", {"success": True})
    assert "d3nexus_refresh_session" in loaded_names
    assert "_process_safety" in loaded_names
    assert "agy_profile_pool" in loaded_names

    # Relative percent-encoded link and file://localhost/ URI resolution
    spaced = tmp_path / "space dir" / "note file.md"
    spaced.parent.mkdir(parents=True, exist_ok=True)
    spaced.write_text("# Note\n", encoding="utf-8")
    localhost_uri = f"file://localhost{urllib.parse.quote(str(spaced.resolve()))}#note"
    rel_uri_doc = tmp_path / "uri_variants.md"
    rel_uri_doc.write_text(
        f"# Variants\n\n- [rel](space%20dir/note%20file.md#note)\n- [lh]({localhost_uri})\n",
        encoding="utf-8",
    )
    assert check_document.check_file(rel_uri_doc) == []

    # compute_server_code_mtime fallback when watched paths do not exist
    monkeypatch.setattr(agy_quota, "_WATCHED_SIBLING_PATHS", (tmp_path / "missing.py",))
    fallback_mtime = agy_quota.compute_server_code_mtime()
    assert isinstance(fallback_mtime, int) and fallback_mtime > 0


def test_list_nested_four_space_fenced_code_blocks_ignored_under_require_toc(
    tmp_path: Path,
) -> None:
    """Support 4-space indented fenced code blocks nested under bulleted and numbered list items under --require-toc."""
    doc_path = tmp_path / "list_nested_fences.md"
    doc_path.write_text(
        "# Guide\n\n"
        "## Table of Contents\n\n"
        "- [Steps](#steps)\n\n"
        "## Steps\n\n"
        "- Bulleted step with 4-space indented fenced example:\n\n"
        "    ```markdown\n"
        "    TODO: example placeholder\n"
        "    [broken](missing.md)\n"
        "    ## Example Heading\n"
        "    ```\n\n"
        "1. Numbered step with 4-space indented fenced example:\n\n"
        "    ```markdown\n"
        "    TODO: numbered placeholder\n"
        "    [broken](missing.md)\n"
        "    ## Example Heading\n"
        "    ```\n",
        encoding="utf-8",
    )

    findings = check_document.check_file(doc_path, require_toc=True)
    assert findings == [], f"Expected 0 findings, got: {findings}"
    assert check_document.heading_structure(doc_path) == [1, 2, 2]

    # Top-level 4-space indented fence markers remain literal (not treated as an open fence)
    literal_doc = tmp_path / "top_level_four_space.md"
    literal_doc.write_text(
        "# Spec\n\n"
        "## Table of Contents\n\n"
        "- [First](#first)\n"
        "- [Second](#second)\n\n"
        "## First\n\n"
        "Plain paragraph.\n\n"
        "    ```text\n\n"
        "## Second\n\n"
        "Body text.\n",
        encoding="utf-8",
    )
    assert check_document.check_file(literal_doc, require_toc=True) == []


def test_load_refresh_session_module_falls_back_on_syntax_error_while_sibling_loader_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep _load_refresh_session_module resilient on mid-edit SyntaxError while _load_sibling_module still raises."""
    fake_repo = tmp_path / "fake_repo"
    fake_script = fake_repo / "scripts" / "agy_quota.py"
    fake_script.parent.mkdir(parents=True, exist_ok=True)
    fake_script.write_text("# stub\n", encoding="utf-8")

    refresh_path = (
        fake_repo
        / "skills"
        / "refresh-session"
        / "resources"
        / "scripts"
        / "refresh_session.py"
    )
    refresh_path.parent.mkdir(parents=True, exist_ok=True)

    saved_sys_mod = sys.modules.pop("d3nexus_refresh_session", None)
    saved_refresh_attr = agy_quota._REFRESH_SESSION_MOD
    monkeypatch.setattr(agy_quota, "__file__", str(fake_script))
    monkeypatch.setattr(agy_quota, "REAL_HOME", str(tmp_path / "isolated_home"))
    monkeypatch.setattr(agy_quota, "_SIBLING_MOD_CACHE", {})
    monkeypatch.setattr(agy_quota, "_REFRESH_SESSION_MOD", None)

    try:
        base_ns = int(time.time()) * 1_000_000_000 + 300_000

        # Cold load with SyntaxError: wrapper returns None while direct _load_sibling_module raises
        _write_atomic_with_ns(refresh_path, "def broken(:\n", base_ns)
        with pytest.raises(SyntaxError):
            agy_quota._load_sibling_module("d3nexus_refresh_session", (refresh_path,))
        assert agy_quota._load_refresh_session_module() is None
        assert agy_quota.parse_agy_models_output("gemini-4-hydrogen-low  desc\n") == [
            "gemini-4-hydrogen-low"
        ]

        # Warm load with valid module, then mid-edit SyntaxError: wrapper returns cached module
        valid_src = (
            "MARKER = 'last_known_good'\n"
            "def parse_agy_models_output(stdout):\n"
            "    return ['from_cached_refresh_session']\n"
        )
        _write_atomic_with_ns(refresh_path, valid_src, base_ns + 1_000)
        warm_mod = agy_quota._load_refresh_session_module()
        assert warm_mod is not None
        assert warm_mod.MARKER == "last_known_good"

        _write_atomic_with_ns(refresh_path, "def broken_again(:\n", base_ns + 2_000)
        with pytest.raises(SyntaxError):
            agy_quota._load_sibling_module("d3nexus_refresh_session", (refresh_path,))

        fallback_mod = agy_quota._load_refresh_session_module()
        assert fallback_mod is warm_mod
        assert agy_quota.parse_agy_models_output("ignored") == [
            "from_cached_refresh_session"
        ]
    finally:
        if saved_sys_mod is not None:
            sys.modules["d3nexus_refresh_session"] = saved_sys_mod
        else:
            sys.modules.pop("d3nexus_refresh_session", None)
        agy_quota._REFRESH_SESSION_MOD = saved_refresh_attr
