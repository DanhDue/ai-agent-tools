"""Integration and unit tests for worker-slot window.title isolation and external-review .vscode/settings.json restore.

Covers BDD scenarios:
- GFHS-HP-03: Worker-slot sync_window_title skips -slot-N checkouts and run_external_review restores benign window.title edits
- GFHS-EC-03: run_external_review unlinks newly created window.title-only .vscode/settings.json when absent before review
- GFHS-ST-01: Non-window.title key, JSON scalar-type, high-precision float, or exponent-overflow mutation in .vscode/settings.json is never overwritten and discards the review round
"""

from __future__ import annotations

import argparse
import contextlib
from decimal import Decimal
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
EXT_REVIEW_DIR = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
EXT_REVIEW_PATH = EXT_REVIEW_DIR / "run_external_review.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import resume_context  # noqa: E402


def _load_external_review_module() -> ModuleType:
    if str(EXT_REVIEW_DIR) not in sys.path:
        sys.path.insert(0, str(EXT_REVIEW_DIR))
    existing = sys.modules.get("run_external_review")
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(
        "run_external_review", EXT_REVIEW_PATH
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["run_external_review"] = mod
    spec.loader.exec_module(mod)
    return mod


rer: Any = _load_external_review_module()

EPIC_REL = ".devtool/epic/demo"
TICKS = "`" * 3
HLD_TEXT = (
    "# Demo\n\n"
    "Integration test roots: tests/\n\n"
    "Integration results: true -> build/demo.xml\n"
)
SCENARIOS_TEXT = (
    f"# Scenarios\n\n{TICKS}gherkin\n"
    "Scenario: [DEMO-HP-01] [Tier C - Integration] Demo\n"
    "  Given a demo\n"
    f"{TICKS}\n"
)


def _git_env() -> dict[str, str]:
    env = os.environ.copy()
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    return env


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=True,
        env=_git_env(),
    ).stdout.strip()


def _git_porcelain_uall(root: Path, *paths: str) -> str:
    cmd = ["git", "-C", str(root), "status", "--porcelain", "-uall"]
    if paths:
        cmd.extend(["--", *paths])
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        check=True,
        env=_git_env(),
    ).stdout.strip()


def _init_epic_repo(
    repo: Path,
    *,
    vscode_settings_bytes: bytes | None = None,
    extra_vscode_files: dict[str, bytes] | None = None,
) -> str:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "gfhs@example.com")
    _git(repo, "config", "user.name", "GFHS Test")
    (repo / ".gitignore").write_text(
        ".devtool/state/\n.devtool/logs/\n.devtool/review_config.json\nbuild/\n",
        encoding="utf-8",
    )
    (repo / "README.md").write_text("# Demo Repo\n", encoding="utf-8")
    if vscode_settings_bytes is not None:
        settings_path = repo / ".vscode" / "settings.json"
        settings_path.parent.mkdir(parents=True, exist_ok=True)
        settings_path.write_bytes(vscode_settings_bytes)
    if extra_vscode_files:
        for rel_name, content_bytes in extra_vscode_files.items():
            extra_path = repo / ".vscode" / rel_name
            extra_path.parent.mkdir(parents=True, exist_ok=True)
            extra_path.write_bytes(content_bytes)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Base commit")
    base_sha = _git(repo, "rev-parse", "HEAD")

    for rel, content in (
        (f"{EPIC_REL}/demo.md", HLD_TEXT),
        (f"{EPIC_REL}/bdd_scenarios.md", SCENARIOS_TEXT),
        (f"{EPIC_REL}/design.md", "# Spec\n"),
        (
            f"{EPIC_REL}/task_1_demo.md",
            '---\nid: "task_1_demo"\nstatus: "done"\n---\n\n# Task 1\n',
        ),
        (
            "tests/test_demo.py",
            "# [DEMO-HP-01]\ndef test_demo_hp_01():\n    assert True\n",
        ),
    ):
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Add epic artefacts")

    xml_path = repo / "build" / "demo.xml"
    xml_path.parent.mkdir(parents=True, exist_ok=True)
    xml_path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<testsuites>\n"
        '  <testsuite name="demo" tests="1">\n'
        '    <testcase name="test_demo_hp_01" classname="test_demo"/>\n'
        "  </testsuite>\n"
        "</testsuites>\n",
        encoding="utf-8",
    )
    return base_sha


def _install_fake_cli_bin(
    bin_dir: Path,
    cli_name: str,
    script_body: str,
) -> Path:
    bin_dir.mkdir(parents=True, exist_ok=True)
    for tool in ("git", "bash", "cat", "sh", "true"):
        tool_path = shutil.which(tool)
        if tool_path is not None:
            link = bin_dir / tool
            if not link.exists():
                link.symlink_to(tool_path)
    py_link = bin_dir / "python3"
    if not py_link.exists():
        py_link.symlink_to(sys.executable)
    cli_path = bin_dir / cli_name
    cli_path.write_text(script_body, encoding="utf-8")
    cli_path.chmod(0o755)
    return cli_path


def _configure_isolated_env(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    bin_dir: Path,
) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("PATH", str(bin_dir))
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("REAL_HOME", str(fake_home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("USER", "testuser")
    monkeypatch.delenv("AGY_PROFILE", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_PROFILE", raising=False)


def _run_review_cli(root: Path, argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    prev_cwd = os.getcwd()
    os.chdir(root)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = rer.main(argv)
    finally:
        os.chdir(prev_cwd)
    return code, out.getvalue(), err.getvalue()


def _fake_title_mutating_codex_script(new_title: str = "Updated By Hook") -> str:
    return (
        "#!/bin/bash\n"
        "cat >/dev/null\n"
        "python3 - <<'PY'\n"
        "import json\n"
        "from pathlib import Path\n"
        "p = Path('.vscode/settings.json')\n"
        "p.parent.mkdir(parents=True, exist_ok=True)\n"
        "data = json.loads(p.read_text(encoding='utf-8')) if p.is_file() else {}\n"
        f"data['window.title'] = {new_title!r}\n"
        "p.write_text(json.dumps(data, indent=4) + '\\n', encoding='utf-8')\n"
        "PY\n"
        'echo "Verdict: PASS"\n'
    )


def test_gfhs_hp_03_slot_skip_and_mandatory_vscode_restore(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[GFHS-HP-03] Worker-slot sync_window_title skips -slot-N checkouts and run_external_review restores benign window.title edits."""
    original_bytes = (
        b'{\n  "editor.formatOnSave": true,\n  "window.title": "Original"\n}\n'
    )
    primary = tmp_path / "ai-agent-tools"
    base_sha = _init_epic_repo(primary, vscode_settings_bytes=original_bytes)

    slot_wt = primary / ".worktrees" / "demo-slot-1"
    _git(primary, "worktree", "add", "-q", str(slot_wt), "-b", "slot/demo-1")

    review_wt = primary / ".worktrees" / "demo"
    _git(primary, "worktree", "add", "-q", str(review_wt), "-b", "epic/demo")
    xml_copy = review_wt / "build" / "demo.xml"
    xml_copy.parent.mkdir(parents=True, exist_ok=True)
    xml_copy.write_text(
        (primary / "build" / "demo.xml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    bin_dir = tmp_path / "bin"
    _install_fake_cli_bin(
        bin_dir,
        "codex",
        _fake_title_mutating_codex_script("Updated By Hook"),
    )
    _configure_isolated_env(monkeypatch, tmp_path, bin_dir)

    resume_context.sync_window_title(
        slot_wt,
        epic_slug="demo",
        stage_override="Stage 3: Implementation",
    )
    assert (slot_wt / ".vscode" / "settings.json").read_bytes() == original_bytes
    assert _git_porcelain_uall(slot_wt) == ""

    empty_slot_wt = tmp_path / ".worktrees" / "standalone-slot-2"
    empty_slot_wt.mkdir(parents=True)
    resume_context.sync_window_title(empty_slot_wt, epic_slug="demo")
    assert not (empty_slot_wt / ".vscode").exists()

    code, _out, err = _run_review_cli(
        review_wt,
        ["run", "--epic-dir", "demo", "--base", base_sha, "--cli", "codex"],
    )
    assert code == 0, f"expected PASS exit 0, got {code}; stderr={err}"
    assert (review_wt / ".vscode" / "settings.json").read_bytes() == original_bytes
    results_text = (review_wt / EPIC_REL / "review_results.md").read_text(
        encoding="utf-8"
    )
    assert "- **Status**: completed" in results_text
    assert "- **Verdict**: PASS" in results_text
    assert _git_porcelain_uall(review_wt, ".vscode") == ""

    _git(review_wt, "add", f"{EPIC_REL}/review_results.md")
    _git(review_wt, "commit", "-q", "-m", "Record review round")
    assert _git_porcelain_uall(review_wt) == ""


class TestGfhsVscodeSettings_Integration:
    """[Tier C - Integration] Subcutaneous git-repository integration suite for GFHS-HP-03, GFHS-EC-03, GFHS-ST-01."""

    def test_gfhs_hp_03_slot_skip_and_mandatory_vscode_restore_integration(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """[GFHS-HP-03] Worker-slot sync_window_title skips -slot-N checkouts and run_external_review restores benign window.title edits."""
        test_gfhs_hp_03_slot_skip_and_mandatory_vscode_restore(tmp_path, monkeypatch)

    def test_gfhs_ec_03_unlinks_newly_created_window_title_only_vscode_settings(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """[GFHS-EC-03] run_external_review unlinks newly created window.title-only .vscode/settings.json when absent before review."""
        repo = tmp_path / "absent-vscode-repo"
        base_sha = _init_epic_repo(repo, vscode_settings_bytes=None)
        assert not (repo / ".vscode").exists()

        bin_dir = tmp_path / "bin"
        _install_fake_cli_bin(
            bin_dir,
            "codex",
            _fake_title_mutating_codex_script("Transient Title"),
        )
        _configure_isolated_env(monkeypatch, tmp_path, bin_dir)

        code, _out, err = _run_review_cli(
            repo,
            ["run", "--epic-dir", "demo", "--base", base_sha, "--cli", "codex"],
        )
        assert code == 0, f"expected PASS exit 0, got {code}; stderr={err}"
        assert not (repo / ".vscode" / "settings.json").exists()
        assert not (repo / ".vscode").exists()
        results_text = (repo / EPIC_REL / "review_results.md").read_text(
            encoding="utf-8"
        )
        assert "- **Status**: completed" in results_text
        assert "- **Verdict**: PASS" in results_text
        assert _git_porcelain_uall(repo, ".vscode") == ""

        _git(repo, "add", f"{EPIC_REL}/review_results.md")
        _git(repo, "commit", "-q", "-m", "Record clean review round")
        assert _git_porcelain_uall(repo) == ""

        # Sibling file created alongside transient settings.json must NOT be clobbered,
        # and tree_changes must still detect the sibling untracked file.
        sha_now = _git(repo, "rev-parse", "HEAD")
        before_status = rer.status_lines(repo)
        before_snap = rer.snapshot_vscode_settings(repo)
        assert before_snap.existed is False
        assert before_snap.vscode_dir_existed is False
        (repo / ".vscode").mkdir(parents=True, exist_ok=True)
        (repo / ".vscode" / "settings.json").write_text(
            '{"window.title": "Transient Title"}\n', encoding="utf-8"
        )
        (repo / ".vscode" / "other.json").write_text(
            '{"keep": true}\n', encoding="utf-8"
        )
        changed = rer.tree_changes(
            repo, before_status, sha_now, before_vscode_settings=before_snap
        )
        assert not (repo / ".vscode" / "settings.json").exists()
        assert (repo / ".vscode" / "other.json").is_file()
        assert changed == ["?? .vscode/other.json"]

        # Pre-existing .vscode directory without settings.json must remain intact after unlinking settings.json.
        repo_with_dir = tmp_path / "existing-vscode-dir-repo"
        _init_epic_repo(
            repo_with_dir,
            vscode_settings_bytes=None,
            extra_vscode_files={"extensions.json": b'{"recommendations": []}\n'},
        )
        sha_dir = _git(repo_with_dir, "rev-parse", "HEAD")
        before_dir_status = rer.status_lines(repo_with_dir)
        before_dir_snap = rer.snapshot_vscode_settings(repo_with_dir)
        assert before_dir_snap.existed is False
        assert before_dir_snap.vscode_dir_existed is True
        (repo_with_dir / ".vscode" / "settings.json").write_text(
            '{"window.title": "Transient Title"}\n', encoding="utf-8"
        )
        changed_dir = rer.tree_changes(
            repo_with_dir,
            before_dir_status,
            sha_dir,
            before_vscode_settings=before_dir_snap,
        )
        assert changed_dir == []
        assert not (repo_with_dir / ".vscode" / "settings.json").exists()
        assert (repo_with_dir / ".vscode" / "extensions.json").is_file()

    @pytest.mark.parametrize(
        ("case_id", "mutated_payload"),
        [
            (
                "key_value_change",
                '{"editor.tabSize": 4, "zoom": 9007199254740992.0, "huge": 1e400, "window.title": "Updated"}\n',
            ),
            (
                "int_to_bool_type_change",
                '{"editor.tabSize": true, "zoom": 9007199254740992.0, "huge": 1e400, "window.title": "Updated"}\n',
            ),
            (
                "high_precision_float_change",
                '{"editor.tabSize": 1, "zoom": 9007199254740993.0, "huge": 1e400, "window.title": "Updated"}\n',
            ),
            (
                "ieee754_exponent_overflow_change",
                '{"editor.tabSize": 1, "zoom": 9007199254740992.0, "huge": 2e400, "window.title": "Updated"}\n',
            ),
        ],
    )
    def test_gfhs_st_01_rejects_key_type_precision_and_overflow_mutations(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        case_id: str,
        mutated_payload: str,
    ) -> None:
        """[GFHS-ST-01] Non-window.title key, JSON scalar-type, high-precision float, or exponent-overflow mutation is never overwritten and discards the review round."""
        original_bytes = (
            b'{"editor.tabSize": 1, "zoom": 9007199254740992.0, '
            b'"huge": 1e400, "window.title": "Original"}\n'
        )
        mutated_bytes = mutated_payload.encode("utf-8")
        repo = tmp_path / f"repo-{case_id}"
        base_sha = _init_epic_repo(repo, vscode_settings_bytes=original_bytes)

        payload_file = tmp_path / f"mutated-{case_id}.json"
        payload_file.write_bytes(mutated_bytes)

        bin_dir = tmp_path / f"bin-{case_id}"
        _install_fake_cli_bin(
            bin_dir,
            "codex",
            (
                "#!/bin/bash\n"
                "cat >/dev/null\n"
                f'cat "{payload_file}" > .vscode/settings.json\n'
                'echo "Verdict: PASS"\n'
            ),
        )
        _configure_isolated_env(monkeypatch, tmp_path, bin_dir)

        code, _out, err = _run_review_cli(
            repo,
            ["run", "--epic-dir", "demo", "--base", base_sha, "--cli", "codex"],
        )
        assert code == 2, f"{case_id}: expected discard exit 2, got {code}"
        assert (repo / ".vscode" / "settings.json").read_bytes() == original_bytes
        assert not (repo / EPIC_REL / "review_results.md").exists()
        assert "tree modified (.vscode/settings.json)" in err
        raw_logs = list((repo / "build" / "reviews").glob("*.raw.log"))
        assert len(raw_logs) == 1
        assert "discarded: tree modified (.vscode/settings.json)" in raw_logs[
            0
        ].read_text(encoding="utf-8")
        assert _git_porcelain_uall(repo) == ""

        # Direct tree_changes check: restore_benign_vscode_window_title() must leave
        # mutated_bytes un-overwritten when evaluated directly on a mutated tree.
        sha_now = _git(repo, "rev-parse", "HEAD")
        before_status = rer.status_lines(repo)
        before_snap = rer.snapshot_vscode_settings(repo)
        (repo / ".vscode" / "settings.json").write_bytes(mutated_bytes)
        changed = rer.tree_changes(
            repo, before_status, sha_now, before_vscode_settings=before_snap
        )
        assert (repo / ".vscode" / "settings.json").read_bytes() == mutated_bytes
        assert changed == [" M .vscode/settings.json"]

    def test_all_five_review_execution_sites_restore_benign_window_title(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Verify run_principal_doc, run_principal, run_adhoc_code, and run_local all snapshot and restore .vscode/settings.json."""
        original_bytes = (
            b'{\n  "editor.formatOnSave": true,\n  "window.title": "Original"\n}\n'
        )
        bin_dir = tmp_path / "bin"
        _install_fake_cli_bin(
            bin_dir,
            "codex",
            _fake_title_mutating_codex_script("Mutated During Site Test"),
        )
        _configure_isolated_env(monkeypatch, tmp_path, bin_dir)

        # 1. run_principal_doc
        repo_doc = tmp_path / "site-principal-doc"
        base_doc = _init_epic_repo(repo_doc, vscode_settings_bytes=original_bytes)
        code_doc, _out, err_doc = _run_review_cli(
            repo_doc,
            [
                "run",
                "--kind",
                "principal",
                "--doc",
                "README.md",
                "--base",
                base_doc,
                "--cli",
                "codex",
            ],
        )
        assert code_doc == 0, f"run_principal_doc failed: {err_doc}"
        assert (repo_doc / ".vscode" / "settings.json").read_bytes() == original_bytes
        assert _git_porcelain_uall(repo_doc) == ""

        # 2. run_principal
        repo_principal = tmp_path / "site-principal"
        base_principal = _init_epic_repo(
            repo_principal, vscode_settings_bytes=original_bytes
        )
        monkeypatch.setattr(rer, "run_gate", lambda *_a, **_kw: (0, "READY", ""))
        code_pr, _out, err_pr = _run_review_cli(
            repo_principal,
            [
                "run",
                "--kind",
                "principal",
                "--epic-dir",
                "demo",
                "--base",
                base_principal,
                "--cli",
                "codex",
            ],
        )
        assert code_pr == 0, f"run_principal failed: {err_pr}"
        assert (
            repo_principal / ".vscode" / "settings.json"
        ).read_bytes() == original_bytes
        principal_md = (repo_principal / EPIC_REL / "principal_review.md").read_text(
            encoding="utf-8"
        )
        assert "- **Status**: completed" in principal_md
        assert _git_porcelain_uall(repo_principal, ".vscode") == ""

        # 3. run_adhoc_code
        repo_adhoc = tmp_path / "site-adhoc-code"
        base_adhoc = _init_epic_repo(repo_adhoc, vscode_settings_bytes=original_bytes)
        code_adhoc, _out, err_adhoc = _run_review_cli(
            repo_adhoc,
            ["run", "--base", base_adhoc, "--cli", "codex"],
        )
        assert code_adhoc == 0, f"run_adhoc_code failed: {err_adhoc}"
        assert (repo_adhoc / ".vscode" / "settings.json").read_bytes() == original_bytes
        assert _git_porcelain_uall(repo_adhoc) == ""

        # 4. run_local
        repo_local = tmp_path / "site-local"
        base_local = _init_epic_repo(repo_local, vscode_settings_bytes=original_bytes)
        sha_local = _git(repo_local, "rev-parse", "HEAD")

        def _fake_local_chat(*_args: Any, **_kwargs: Any) -> Any:
            settings = repo_local / ".vscode" / "settings.json"
            data = json.loads(settings.read_text(encoding="utf-8"))
            data["window.title"] = "Mutated During Local Pass"
            settings.write_text(json.dumps(data, indent=4) + "\n", encoding="utf-8")
            return rer.local_review.Reply(
                content="Verdict: PASS\n",
                done_reason="stop",
                error=None,
            )

        monkeypatch.setattr(rer.local_review, "chat", _fake_local_chat)
        local_args = argparse.Namespace(
            epic_dir="demo",
            base=base_local,
            cli="ollama",
            model="local-test",
            host="http://localhost:11434",
            num_ctx=8192,
            timeout=30,
            thinking_level=None,
            kind="code",
            max_rounds=3,
        )
        code_local = rer.run_local(
            repo_local, local_args, sha_local, "audit ok", "results ok", 8192
        )
        assert code_local == 0
        assert (repo_local / ".vscode" / "settings.json").read_bytes() == original_bytes
        local_md = (repo_local / EPIC_REL / "review_results.md").read_text(
            encoding="utf-8"
        )
        assert "- **Status**: completed" in local_md
        assert _git_porcelain_uall(repo_local, ".vscode") == ""


def test_is_pool_slot_worktree_detection_cases(tmp_path: Path) -> None:
    """Verify _is_pool_slot_worktree detects .worktrees slot dirs, replay_worktree, and .git gitdir markers."""
    slot_dir = tmp_path / ".worktrees" / "epic_alpha-slot-3"
    slot_dir.mkdir(parents=True)
    assert resume_context._is_pool_slot_worktree(slot_dir) is True

    replay_dir = tmp_path / "replay_worktree"
    replay_dir.mkdir()
    assert resume_context._is_pool_slot_worktree(replay_dir) is True

    non_worktree_slot = tmp_path / "app-slot-1"
    non_worktree_slot.mkdir()
    assert resume_context._is_pool_slot_worktree(non_worktree_slot) is False

    normal_dir = tmp_path / "epic_alpha"
    normal_dir.mkdir()
    assert resume_context._is_pool_slot_worktree(normal_dir) is False

    renamed_slot = tmp_path / "custom_checkout_name"
    renamed_slot.mkdir()
    (renamed_slot / ".git").write_text(
        "gitdir: /repo/.git/worktrees/epic_alpha-slot-12\n", encoding="utf-8"
    )
    assert resume_context._is_pool_slot_worktree(renamed_slot) is True

    renamed_slot_slash = tmp_path / "custom_checkout_slash"
    renamed_slot_slash.mkdir()
    (renamed_slot_slash / ".git").write_text(
        "gitdir: /repo/.git/worktrees/epic_alpha-slot-4/\n", encoding="utf-8"
    )
    assert resume_context._is_pool_slot_worktree(renamed_slot_slash) is True

    regular_wt = tmp_path / "epic_worktree"
    regular_wt.mkdir()
    (regular_wt / ".git").write_text(
        "gitdir: /repo/.git/worktrees/epic_alpha\n", encoding="utf-8"
    )
    assert resume_context._is_pool_slot_worktree(regular_wt) is False


def test_strict_json_decimal_and_equality_semantics() -> None:
    """Verify lossless Decimal float parsing, non-standard constant rejection, and type-exact equality."""
    assert rer._parse_strict_json_decimal("9007199254740992.0") != (
        rer._parse_strict_json_decimal("9007199254740993.0")
    )
    assert rer._parse_strict_json_decimal("1e400") != (
        rer._parse_strict_json_decimal("2e400")
    )
    for bad_token in ("NaN", "Infinity", "-Infinity", "1e999999999999999999999999"):
        with pytest.raises(ValueError):
            rer._parse_strict_json_decimal(bad_token)
    with pytest.raises(ValueError):
        rer._reject_nonstandard_json_constant("NaN")

    assert rer._json_strict_equal(1, True) is False
    assert rer._json_strict_equal(0, False) is False
    assert rer._json_strict_equal(1, Decimal("1.0")) is False
    assert rer._json_strict_equal({"a": [1, {"b": True}]}, {"a": [1, {"b": True}]})
    assert rer._json_strict_equal({"a": [1, 2]}, {"a": [1]}) is False
    assert rer._json_strict_equal({"a": 1}, {"a": 1, "b": 2}) is False
    assert rer._json_strict_equal(None, None) is True


def test_restore_benign_vscode_window_title_fail_closed_cases(tmp_path: Path) -> None:
    """Verify fail-closed behavior for deletion, invalid JSON, non-string title, moved HEAD, and legacy callers."""
    original_bytes = b'{"editor.tabSize": 2, "window.title": "Orig"}\n'
    repo = tmp_path / "fail-closed-repo"
    _init_epic_repo(repo, vscode_settings_bytes=original_bytes)
    settings_path = repo / ".vscode" / "settings.json"

    snap = rer.snapshot_vscode_settings(repo)
    assert snap.existed is True
    assert snap.raw_bytes == original_bytes
    assert snap.vscode_dir_existed is True

    # Unchanged file returns False without rewriting
    assert rer.restore_benign_vscode_window_title(repo, snap) is False

    # Deleted file returns False and is NOT recreated
    settings_path.unlink()
    assert rer.restore_benign_vscode_window_title(repo, snap) is False
    assert not settings_path.exists()

    # Invalid JSON, non-dict JSON, non-standard JSON constant, non-string window.title
    for bad_payload in (
        b"{not valid json",
        b'["array"]',
        b'{"editor.tabSize": 2, "x": NaN, "window.title": "New"}',
        b'{"editor.tabSize": 2, "window.title": 123}',
        b"\xff\xfe",
    ):
        settings_path.write_bytes(bad_payload)
        assert rer.restore_benign_vscode_window_title(repo, snap) is False
        assert settings_path.read_bytes() == bad_payload

    # Restore valid state, then verify extra key when absent before fails closed
    absent_snap = rer.VsCodeSettingsSnapshot(
        existed=False, raw_bytes=None, vscode_dir_existed=False
    )
    settings_path.write_bytes(b'{"window.title": "A", "extra": 1}\n')
    assert rer.restore_benign_vscode_window_title(repo, absent_snap) is False
    assert settings_path.is_file()

    # Pre-existing invalid JSON snapshot or missing raw_bytes fails closed
    bad_prev_snap = rer.VsCodeSettingsSnapshot(
        existed=True, raw_bytes=b"{bad", vscode_dir_existed=True
    )
    settings_path.write_bytes(b'{"window.title": "New"}\n')
    assert rer.restore_benign_vscode_window_title(repo, bad_prev_snap) is False

    missing_bytes_snap = rer.VsCodeSettingsSnapshot(
        existed=True, raw_bytes=None, vscode_dir_existed=True
    )
    assert rer.restore_benign_vscode_window_title(repo, missing_bytes_snap) is False

    # Symlink replacement fails closed without writing through or unlinking target
    symlink_target = tmp_path / "outside-target.json"
    symlink_target.write_bytes(b'{"editor.tabSize": 2, "window.title": "Symlinked"}\n')
    settings_path.unlink()
    settings_path.symlink_to(symlink_target)
    assert rer.restore_benign_vscode_window_title(repo, snap) is False
    assert settings_path.is_symlink()
    assert (
        symlink_target.read_bytes()
        == b'{"editor.tabSize": 2, "window.title": "Symlinked"}\n'
    )
    settings_path.unlink()

    # Legacy tree_changes(root, before, sha) without before_vscode_settings stays compatible
    settings_path.write_bytes(original_bytes)
    sha = _git(repo, "rev-parse", "HEAD")
    before = rer.status_lines(repo)
    settings_path.write_bytes(b'{"editor.tabSize": 2, "window.title": "Hook"}\n')
    legacy_changed = rer.tree_changes(repo, before, sha)
    assert legacy_changed == [" M .vscode/settings.json"]
    assert (
        settings_path.read_bytes() == b'{"editor.tabSize": 2, "window.title": "Hook"}\n'
    )

    # When HEAD moved during review, tree_changes must NOT restore .vscode/settings.json
    settings_path.write_bytes(original_bytes)
    before_moved = rer.status_lines(repo)
    snap_moved = rer.snapshot_vscode_settings(repo)
    (repo / "extra.txt").write_text("moved\n", encoding="utf-8")
    _git(repo, "add", "extra.txt")
    _git(repo, "commit", "-q", "-m", "Move HEAD")
    settings_path.write_bytes(b'{"editor.tabSize": 2, "window.title": "AfterMove"}\n')
    moved_changed = rer.tree_changes(
        repo, before_moved, sha, before_vscode_settings=snap_moved
    )
    assert moved_changed[0] == "HEAD"
    assert " M .vscode/settings.json" in moved_changed
    assert (
        settings_path.read_bytes()
        == b'{"editor.tabSize": 2, "window.title": "AfterMove"}\n'
    )
