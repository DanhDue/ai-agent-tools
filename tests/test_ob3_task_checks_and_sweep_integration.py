"""Integration tests for Batch 3 Task 05 (#2544, #2631, #2611)."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import textwrap
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
RUN_TASK_CHECKS = SCRIPTS_DIR / "run_task_checks.py"
MANAGE_WORKER_POOL = SCRIPTS_DIR / "manage_worker_pool.py"
TASK_CONTRACT = SCRIPTS_DIR / "task_contract.py"
RESUME_CONTEXT = REPO_ROOT / "scripts" / "resume_context.py"
GRAMMAR_DOC = (
    REPO_ROOT / "skills" / "dev-designer" / "references" / "verification-row-grammar.md"
)

STANDING_QUESTIONS = (
    "Is the root cause in product code, the test double, or both? "
    "Why did earlier tasks' Verification rows not catch it? "
    "Note: a revert that makes a test pass names a trigger, not a cause."
)


def _git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=check,
    )


def _init_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "test@example.invalid")
    _git(repo, "config", "user.name", "Test Runner")


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _write_task_file(
    task_path: Path,
    *,
    allowed_lines: list[str],
    red_cmd: str,
    red_expect: str = 'exit 1; contains "FAILED"',
    green_cmd: str = "python3 -c 'print(\"ok\")'",
    green_expect: str = 'exit 0; contains "ok"',
) -> None:
    task_path.parent.mkdir(parents=True, exist_ok=True)
    allowed_block = "\n".join(f"- `{item}`" for item in allowed_lines)
    content = (
        f'---\nid: "{task_path.stem}"\nstatus: "todo"\nepic: "demo"\n---\n\n'
        "# Demo Task\n\n"
        "## Files\n\n"
        "Allowed files:\n"
        f"{allowed_block}\n\n"
        "## Verification\n\n"
        "| ID | Phase | Command | Expect | Needs |\n"
        "|---|---|---|---|---|\n"
        f"| V1 | RED | `{red_cmd}` | {red_expect} | — |\n"
        f"| V2 | GREEN | `{green_cmd}` | {green_expect} | — |\n\n"
        "## Definition of Done\n\n"
        "- [x] Demo item (V1, V2) — ok\n"
    )
    task_path.write_text(content, encoding="utf-8")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_ob3_hp_05_condition5_ancestor_and_sweep_commits(tmp_path: Path) -> None:
    """Ancestor Condition 5 inspects each commit; brief has standing questions; sweep prints outside commits."""
    repo = tmp_path / "repo"
    _init_repo(repo)
    (repo / "src").mkdir()
    (repo / "src" / "allowed.py").write_text("X = 1\n", encoding="utf-8")
    (repo / "src" / "other.py").write_text("Y = 1\n", encoding="utf-8")
    task_path = repo / ".devtool" / "epic" / "demo" / "task_01_demo.md"
    red_cmd = "python3 -c 'raise SystemExit(1)'"
    _write_task_file(
        task_path,
        allowed_lines=["src/allowed.py"],
        red_cmd=red_cmd,
        red_expect="exit 1",
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "base")
    c0 = _git(repo, "rev-parse", "HEAD").stdout.strip()

    tc = _load_module("task_contract_ob3_test", TASK_CONTRACT)
    t0, _ = tc.fingerprint(repo)

    # Intervening commit touching only non-Allowed file
    (repo / "src" / "other.py").write_text("Y = 2\n", encoding="utf-8")
    _git(repo, "add", "src/other.py")
    _git(repo, "commit", "-m", "other change")
    c1 = _git(repo, "rev-parse", "HEAD").stdout.strip()

    # Make verify tree differ from c0/red tree by editing allowed.py in worktree
    (repo / "src" / "allowed.py").write_text("X = 2\n", encoding="utf-8")
    t1, patch1 = tc.fingerprint(repo)
    assert t1 != t0
    assert patch1 is not None

    evidence_path = (
        repo / ".devtool" / "epic" / "demo" / "evidence" / "task_01_demo.json"
    )
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    red_row = {
        "id": "V1",
        "phase": "RED",
        "command": red_cmd,
        "expect": "exit 1",
        "outcome": "PASS",
    }
    green_row = {
        "id": "V2",
        "phase": "GREEN",
        "command": "python3 -c 'print(\"ok\")'",
        "expect": 'exit 0; contains "ok"',
        "outcome": "PASS",
    }
    evidence_data: dict[str, Any] = {
        "schema": 1,
        "task": "task_01_demo",
        "runs": {
            "red": {
                "head": c0,
                "tree": t0,
                "patch_id": None,
                "started": "2026-01-01T00:00:00Z",
                "finished": "2026-01-01T00:00:01Z",
                "rows": [red_row],
                "passed": True,
            },
            "verify": {
                "head": c1,
                "tree": t1,
                "patch_id": patch1,
                "started": "2026-01-01T00:00:02Z",
                "finished": "2026-01-01T00:00:03Z",
                "rows": [green_row],
                "passed": True,
            },
        },
    }
    evidence_path.write_text(json.dumps(evidence_data), encoding="utf-8")
    problems_clean = tc.evaluate_done_gate(task_path)
    assert not any("condition 5" in p for p in problems_clean), problems_clean

    # Modify-then-revert of Allowed file across c2 and c3 (net diff c0..c3 omits src/allowed.py)
    _git(repo, "checkout", "--", "src/allowed.py")
    (repo / "src" / "allowed.py").write_text("X = 99\n", encoding="utf-8")
    _git(repo, "add", "src/allowed.py")
    _git(repo, "commit", "-m", "modify allowed")
    (repo / "src" / "allowed.py").write_text("X = 1\n", encoding="utf-8")
    _git(repo, "add", "src/allowed.py")
    _git(repo, "commit", "-m", "revert allowed")
    c3 = _git(repo, "rev-parse", "HEAD").stdout.strip()

    assert not tc._is_non_allowed_ancestor(repo, c0, c3, ["src/allowed.py"])

    (repo / "src" / "allowed.py").write_text("X = 2\n", encoding="utf-8")
    t3, patch3 = tc.fingerprint(repo)
    evidence_data["runs"]["verify"]["head"] = c3
    evidence_data["runs"]["verify"]["tree"] = t3
    evidence_data["runs"]["verify"]["patch_id"] = patch3
    evidence_path.write_text(json.dumps(evidence_data), encoding="utf-8")
    problems_reverted = tc.evaluate_done_gate(task_path)
    assert any("condition 5" in p for p in problems_reverted), problems_reverted

    # Direct max_commits cap check
    assert not tc._is_non_allowed_ancestor(
        repo, c0, c1, ["src/allowed.py"], max_commits=0
    )

    # Check non-linear merge commit rejection
    _git(repo, "checkout", "-b", "side", c0)
    (repo / "src" / "other.py").write_text("Y = 42\n", encoding="utf-8")
    _git(repo, "add", "src/other.py")
    _git(repo, "commit", "-m", "side other")
    _git(repo, "checkout", "main")
    _git(repo, "merge", "--no-ff", "-X", "ours", "-m", "merge side", "side")
    c_merge = _git(repo, "rev-parse", "HEAD").stdout.strip()
    assert not tc._is_non_allowed_ancestor(repo, c0, c_merge, ["src/allowed.py"])

    # Check resume_context fix-planner standing regression questions
    rc = _load_module("resume_context_ob3_test", RESUME_CONTEXT)
    assert STANDING_QUESTIONS in rc.FIX_PLANNER_SECTIONS
    assert STANDING_QUESTIONS in rc._BRIEF_ROLE_CONTRACTS["fix-planner"][0]

    # Check manage_worker_pool.py sweep-observations --list against evidence-based ownership
    sweep_repo = tmp_path / "sweep_repo"
    _init_repo(sweep_repo)
    (sweep_repo / "src").mkdir()
    (sweep_repo / "src" / "app.py").write_text("v = 0\n", encoding="utf-8")
    _git(sweep_repo, "add", ".")
    _git(sweep_repo, "commit", "-m", "initial")

    _git(sweep_repo, "checkout", "-b", "epic/demo")
    (sweep_repo / "src" / "app.py").write_text("v = 1\n", encoding="utf-8")
    ev = sweep_repo / ".devtool" / "epic" / "demo" / "evidence" / "task_01_feat.json"
    ev.parent.mkdir(parents=True, exist_ok=True)
    ev.write_text('{"schema": 1, "runs": {}}', encoding="utf-8")
    _git(sweep_repo, "add", ".")
    _git(sweep_repo, "commit", "-m", "task_01 commit")

    (sweep_repo / "src" / "bypass.py").write_text("bypass = True\n", encoding="utf-8")
    _git(sweep_repo, "add", "src/bypass.py")
    _git(sweep_repo, "commit", "-m", "fix: docs typo")
    outside_short = _git(sweep_repo, "rev-parse", "--short", "HEAD").stdout.strip()

    notes = sweep_repo / ".devtool" / "epic" / "demo" / "review_audit_notes.jsonl"
    notes.write_text(
        json.dumps(
            {
                "task_id": "task_01_feat",
                "origin_pass": 1,
                "observations": [{"id": "obs-1", "text": "Check naming"}],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    _git(sweep_repo, "add", ".")
    _git(sweep_repo, "commit", "-m", "record observation")

    proc = subprocess.run(
        [
            sys.executable,
            str(MANAGE_WORKER_POOL),
            "sweep-observations",
            "--epic-dir",
            "demo",
            "--epic-slug",
            "demo",
            "--list",
            "--base",
            "main",
        ],
        cwd=sweep_repo,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "Commits outside tasks:" in proc.stdout
    assert outside_short in proc.stdout
    assert "fix: docs typo" in proc.stdout
    assert "task_01 commit" not in proc.stdout
    assert "record observation" not in proc.stdout
    assert proc.stdout.index("Commits outside tasks:") < proc.stdout.index("UNSWEPT")

    proc_json = subprocess.run(
        [
            sys.executable,
            str(MANAGE_WORKER_POOL),
            "sweep-observations",
            "--epic-dir",
            "demo",
            "--epic-slug",
            "demo",
            "--list",
            "--base",
            "main",
            "--json",
        ],
        cwd=sweep_repo,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_json.returncode == 0, proc_json.stderr
    payload = json.loads(proc_json.stdout)
    outside_items = payload.get("commits_outside_tasks")
    assert isinstance(outside_items, list) and len(outside_items) == 1
    assert outside_items[0]["short"] == outside_short
    assert outside_items[0]["title"] == "fix: docs typo"


def test_ob3_ec_04_red_hold_back_tracked_and_untracked(tmp_path: Path) -> None:
    """red --hold-back preserves index state, modes, SHA-256, handles SIGTERM and failed restore."""
    repo = tmp_path / "repo"
    _init_repo(repo)
    (repo / "tracked.py").write_text('VALUE = "head"\n', encoding="utf-8")
    os.chmod(repo / "tracked.py", 0o644)
    (repo / "pkg").mkdir()
    (repo / "pkg" / "mod.py").write_text("M = 0\n", encoding="utf-8")
    os.chmod(repo / "pkg" / "mod.py", 0o644)

    task_path = repo / ".devtool" / "epic" / "demo" / "task_01_hold.md"
    red_check = (
        'python3 -c "import pathlib, subprocess; '
        "assert pathlib.Path('tracked.py').read_text().strip() == 'VALUE = \\\"head\\\"'; "
        "assert subprocess.check_output(['git', 'show', ':tracked.py'], text=True).strip() == 'VALUE = \\\"staged\\\"'; "
        "assert not pathlib.Path('staged_new.py').exists(); "
        "assert subprocess.check_output(['git', 'show', ':staged_new.py'], text=True).strip() == 'NEW = \\\"staged_new\\\"'; "
        "assert not pathlib.Path('untracked.py').exists(); "
        "print('FAILED') or (_ for _ in ()).throw(SystemExit(1))\""
    )
    _write_task_file(
        task_path,
        allowed_lines=["tracked.py", "staged_new.py", "untracked.py"],
        red_cmd=red_check,
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "base")

    # Stage partial change on tracked.py, then overwrite worktree with different content and mode
    (repo / "tracked.py").write_text('VALUE = "staged"\n', encoding="utf-8")
    _git(repo, "add", "tracked.py")
    (repo / "tracked.py").write_text('VALUE = "worktree"\n', encoding="utf-8")
    os.chmod(repo / "tracked.py", 0o755)
    tracked_sha = _sha256(repo / "tracked.py")

    # Stage a brand-new file absent from HEAD
    (repo / "staged_new.py").write_text('NEW = "staged_new"\n', encoding="utf-8")
    os.chmod(repo / "staged_new.py", 0o644)
    _git(repo, "add", "staged_new.py")
    staged_new_sha = _sha256(repo / "staged_new.py")

    # Create an untracked file with non-default mode
    (repo / "untracked.py").write_text('UNTR = "untracked"\n', encoding="utf-8")
    os.chmod(repo / "untracked.py", 0o640)
    untracked_sha = _sha256(repo / "untracked.py")

    backup_root = tmp_path / "backups"
    backup_root.mkdir()
    env = dict(os.environ)
    env["TMPDIR"] = str(backup_root)

    # Normal run: restores worktree + mode + SHA-256 while preserving index
    proc = subprocess.run(
        [
            sys.executable,
            str(RUN_TASK_CHECKS),
            "red",
            str(task_path),
            "--hold-back",
            "tracked.py",
            "--hold-back",
            "staged_new.py",
            "--hold-back",
            "untracked.py",
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert _sha256(repo / "tracked.py") == tracked_sha
    assert stat.S_IMODE(os.lstat(repo / "tracked.py").st_mode) == 0o755
    assert _git(repo, "show", ":tracked.py").stdout == 'VALUE = "staged"\n'
    assert _sha256(repo / "staged_new.py") == staged_new_sha
    assert stat.S_IMODE(os.lstat(repo / "staged_new.py").st_mode) == 0o644
    assert _git(repo, "show", ":staged_new.py").stdout == 'NEW = "staged_new"\n'
    assert _sha256(repo / "untracked.py") == untracked_sha
    assert stat.S_IMODE(os.lstat(repo / "untracked.py").st_mode) == 0o640
    assert (
        _git(
            repo, "ls-files", "--error-unmatch", "untracked.py", check=False
        ).returncode
        != 0
    )
    assert list(backup_root.glob("d3nexus-holdback-*")) == []

    # Reject missing and escaping paths
    for bad in ("does_not_exist.py", "../escape.py"):
        bad_proc = subprocess.run(
            [
                sys.executable,
                str(RUN_TASK_CHECKS),
                "red",
                str(task_path),
                "--hold-back",
                bad,
            ],
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert bad_proc.returncode == 2, (bad, bad_proc.stdout, bad_proc.stderr)

    # SIGTERM recovery restores files and index state
    marker = tmp_path / "holdback_active.flag"
    sig_task = repo / ".devtool" / "epic" / "demo" / "task_02_sig.md"
    sig_cmd = (
        f'python3 -c "import pathlib, time; '
        f"assert pathlib.Path('tracked.py').read_text().strip() == 'VALUE = \\\"head\\\"'; "
        f"assert not pathlib.Path('untracked.py').exists(); "
        f"pathlib.Path('{marker}').write_text('ready'); time.sleep(30)\""
    )
    _write_task_file(
        sig_task,
        allowed_lines=["tracked.py", "untracked.py"],
        red_cmd=sig_cmd,
    )
    _git(repo, "add", str(sig_task.relative_to(repo)))
    _git(
        repo, "commit", "--only", str(sig_task.relative_to(repo)), "-m", "add sig task"
    )

    child = subprocess.Popen(
        [
            sys.executable,
            str(RUN_TASK_CHECKS),
            "red",
            str(sig_task),
            "--hold-back",
            "tracked.py",
            "--hold-back",
            "untracked.py",
        ],
        cwd=repo,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + 10.0
    while not marker.exists() and child.poll() is None and time.monotonic() < deadline:
        time.sleep(0.05)
    if not marker.exists():
        out, err = child.communicate(timeout=5)
        raise AssertionError(
            f"RED command did not start (rc={child.returncode}): stdout={out!r} stderr={err!r}"
        )
    child.send_signal(signal.SIGTERM)
    _, _ = child.communicate(timeout=10)
    assert child.returncode != 0
    assert _sha256(repo / "tracked.py") == tracked_sha
    assert stat.S_IMODE(os.lstat(repo / "tracked.py").st_mode) == 0o755
    assert _git(repo, "show", ":tracked.py").stdout == 'VALUE = "staged"\n'
    assert _sha256(repo / "untracked.py") == untracked_sha
    assert stat.S_IMODE(os.lstat(repo / "untracked.py").st_mode) == 0o640

    # Failed restoration retains backup dir + manifest.json and prints recovery instructions
    (repo / "pkg" / "mod.py").write_text("M = 99\n", encoding="utf-8")
    mod_sha = _sha256(repo / "pkg" / "mod.py")
    fail_task = repo / ".devtool" / "epic" / "demo" / "task_03_fail.md"
    fail_cmd = (
        "python3 -c \"import os; os.chmod('pkg', 0o555); "
        "print('FAILED') or (_ for _ in ()).throw(SystemExit(1))\""
    )
    _write_task_file(
        fail_task,
        allowed_lines=["pkg/mod.py"],
        red_cmd=fail_cmd,
    )
    _git(repo, "add", str(fail_task.relative_to(repo)))
    _git(
        repo,
        "commit",
        "--only",
        str(fail_task.relative_to(repo)),
        "-m",
        "add fail task",
    )

    try:
        fail_proc = subprocess.run(
            [
                sys.executable,
                str(RUN_TASK_CHECKS),
                "red",
                str(fail_task),
                "--hold-back",
                "pkg/mod.py",
            ],
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert fail_proc.returncode != 0
        retained = list(backup_root.glob("d3nexus-holdback-*"))
        assert len(retained) == 1, retained
        manifest = retained[0] / "manifest.json"
        assert manifest.is_file()
        manifest_data = json.loads(manifest.read_text(encoding="utf-8"))
        assert manifest_data["entries"][0]["sha256"] == mod_sha
        backup_blob = retained[0] / manifest_data["entries"][0]["backup_file"]
        assert _sha256(backup_blob) == mod_sha
        assert "manifest.json" in fail_proc.stderr
    finally:
        os.chmod(repo / "pkg", 0o755)


def _copy_kit_tree(dest: Path) -> None:
    rel_dirs = [
        Path("scripts"),
        Path("skills/dev-implementation/resources/scripts"),
        Path("skills/quality_check/resources/scripts"),
        Path("evals/claim-evidence-rules"),
    ]
    for rel in rel_dirs:
        shutil.copytree(REPO_ROOT / rel, dest / rel)


def test_ob3_ar_01_temp_worktree_import_no_sys_path_leak(tmp_path: Path) -> None:
    """Loading kit modules across two temporary worktrees keeps sys.path clean and origins accurate."""
    wt_a = tmp_path / "wt_a"
    wt_b = tmp_path / "wt_b"
    _copy_kit_tree(wt_a)
    _copy_kit_tree(wt_b)

    driver = textwrap.dedent(
        """\
        import importlib.util
        import sys
        from pathlib import Path

        wt_a = Path(sys.argv[1]).resolve()
        wt_b = Path(sys.argv[2]).resolve()

        def load(name: str, path: Path):
            spec = importlib.util.spec_from_file_location(name, path)
            assert spec is not None and spec.loader is not None
            mod = importlib.util.module_from_spec(spec)
            sys.modules[name] = mod
            spec.loader.exec_module(mod)
            return mod

        def assert_no_leak(label: str):
            leaked = [
                p for p in sys.path
                if str(wt_a) in p or str(wt_b) in p
            ]
            assert not leaked, f"{label}: leaked sys.path entries: {leaked}"

        def assert_under(label: str, mod, root: Path):
            mod_file = Path(mod.__file__).resolve()
            assert mod_file.is_relative_to(root), f"{label}: expected under {root}, got {mod_file}"

        rel_targets = [
            ("audit_epic", "skills/dev-implementation/resources/scripts/audit_epic.py"),
            ("run_task_checks", "skills/dev-implementation/resources/scripts/run_task_checks.py"),
            ("prove_epic_tests", "skills/dev-implementation/resources/scripts/prove_epic_tests.py"),
            ("sync_task_status", "skills/dev-implementation/resources/scripts/sync_task_status.py"),
            ("run_scenarios", "evals/claim-evidence-rules/run_scenarios.py"),
        ]

        for name, rel in rel_targets:
            mod_a = load(f"{name}_a", wt_a / rel)
            if name == "run_task_checks":
                mod_a._load_check_exposure()
                mod_a._load_worktree_storage()
            elif name == "run_scenarios":
                mod_a._exposure()
            assert_no_leak(f"{name}:after_a")

            mod_b = load(f"{name}_b", wt_b / rel)
            if name == "audit_epic":
                assert_under("audit_epic.tc", mod_b.tc, wt_b)
                assert_under("audit_epic.cb", mod_b.cb, wt_b)
                assert_under("audit_epic.rtc", mod_b.rtc, wt_b)
                assert_under("audit_epic.design_risks", mod_b.design_risks, wt_b)
            elif name == "run_task_checks":
                assert_under("run_task_checks._tc", mod_b._tc, wt_b)
                exp_b = mod_b._load_check_exposure()
                ws_b = mod_b._load_worktree_storage()
                assert_under("run_task_checks.check_exposure", exp_b, wt_b)
                assert_under("run_task_checks._worktree_storage", ws_b, wt_b)
            elif name == "prove_epic_tests":
                assert_under("prove_epic_tests.audit_epic", mod_b.audit_epic, wt_b)
                assert_under("prove_epic_tests.run_task_checks", mod_b.run_task_checks, wt_b)
                assert_under("prove_epic_tests.task_contract", mod_b.task_contract, wt_b)
            elif name == "sync_task_status":
                assert_under("sync_task_status.tc", mod_b.tc, wt_b)
                assert_under("sync_task_status._state_envelope", mod_b._state_envelope, wt_b)
            elif name == "run_scenarios":
                exp_mod_b, _ = mod_b._exposure()
                assert_under("run_scenarios.check_exposure", exp_mod_b, wt_b)
            assert_no_leak(f"{name}:after_b")
        """
    )
    proc = subprocess.run(
        [sys.executable, "-c", driver, str(wt_a), str(wt_b)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout

    grammar_text = GRAMMAR_DOC.read_text(encoding="utf-8")
    assert "base branch before freezing" in grammar_text
    assert "one row per suite" in grammar_text


def test_ob3_condition5_rejects_intervening_own_evidence_commit(
    tmp_path: Path,
) -> None:
    """Condition 5 rejects an intervening commit touching the task's own evidence file."""
    repo = tmp_path / "repo"
    _init_repo(repo)
    (repo / "src").mkdir()
    (repo / "src" / "allowed.py").write_text("X = 1\n", encoding="utf-8")
    task_path = repo / ".devtool" / "epic" / "demo" / "task_01_demo.md"
    red_cmd = "python3 -c 'raise SystemExit(1)'"
    _write_task_file(
        task_path,
        allowed_lines=["src/allowed.py"],
        red_cmd=red_cmd,
        red_expect="exit 1",
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "base")
    c0 = _git(repo, "rev-parse", "HEAD").stdout.strip()

    tc = _load_module("task_contract_ob3_own_ev_test", TASK_CONTRACT)
    t0, _ = tc.fingerprint(repo)

    evidence_path = (
        repo / ".devtool" / "epic" / "demo" / "evidence" / "task_01_demo.json"
    )
    own_evidence_rel = evidence_path.relative_to(repo).as_posix()
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_path.write_text('{"schema": 1, "runs": {}}\n', encoding="utf-8")
    _git(repo, "add", own_evidence_rel)
    _git(repo, "commit", "-m", "touch own evidence")
    c1 = _git(repo, "rev-parse", "HEAD").stdout.strip()

    assert not tc._is_non_allowed_ancestor(
        repo,
        c0,
        c1,
        ["src/allowed.py"],
        own_evidence_rel=own_evidence_rel,
    )

    (repo / "src" / "allowed.py").write_text("X = 2\n", encoding="utf-8")
    t1, patch1 = tc.fingerprint(repo)
    assert t1 != t0
    assert patch1 is not None

    evidence_data: dict[str, Any] = {
        "schema": 1,
        "task": "task_01_demo",
        "runs": {
            "red": {
                "head": c0,
                "tree": t0,
                "patch_id": None,
                "started": "2026-01-01T00:00:00Z",
                "finished": "2026-01-01T00:00:01Z",
                "rows": [
                    {
                        "id": "V1",
                        "phase": "RED",
                        "command": red_cmd,
                        "expect": "exit 1",
                        "outcome": "PASS",
                    }
                ],
                "passed": True,
            },
            "verify": {
                "head": c1,
                "tree": t1,
                "patch_id": patch1,
                "started": "2026-01-01T00:00:02Z",
                "finished": "2026-01-01T00:00:03Z",
                "rows": [
                    {
                        "id": "V2",
                        "phase": "GREEN",
                        "command": "python3 -c 'print(\"ok\")'",
                        "expect": 'exit 0; contains "ok"',
                        "outcome": "PASS",
                    }
                ],
                "passed": True,
            },
        },
    }
    evidence_path.write_text(json.dumps(evidence_data), encoding="utf-8")
    problems = tc.evaluate_done_gate(task_path)
    assert (
        "condition 5: red and verify were recorded on different commits" in problems
    ), problems


def test_ob3_load_module_from_path_missing_file_raises_module_not_found(
    tmp_path: Path,
) -> None:
    """Missing files raise ModuleNotFoundError (subclass of ImportError) with clean sys.path."""
    missing_dir = tmp_path / "missing_pkg"
    missing_search = tmp_path / "missing_search"
    driver = textwrap.dedent(
        """\
        import importlib.util
        import sys
        from pathlib import Path

        repo_root = Path(sys.argv[1]).resolve()
        missing_dir = Path(sys.argv[2]).resolve()
        missing_search = Path(sys.argv[3]).resolve()

        targets = [
            ("sync_task_status", "skills/dev-implementation/resources/scripts/sync_task_status.py"),
            ("audit_epic", "skills/dev-implementation/resources/scripts/audit_epic.py"),
            ("run_task_checks", "skills/dev-implementation/resources/scripts/run_task_checks.py"),
            ("prove_epic_tests", "skills/dev-implementation/resources/scripts/prove_epic_tests.py"),
            ("manage_worker_pool", "skills/dev-implementation/resources/scripts/manage_worker_pool.py"),
            ("task_contract", "skills/dev-implementation/resources/scripts/task_contract.py"),
            ("run_scenarios", "evals/claim-evidence-rules/run_scenarios.py"),
        ]
        for label, rel in targets:
            spec = importlib.util.spec_from_file_location(f"missing_test_{label}", repo_root / rel)
            assert spec is not None and spec.loader is not None
            mod = importlib.util.module_from_spec(spec)
            sys.modules[f"missing_test_{label}"] = mod
            spec.loader.exec_module(mod)

            mod_name = f"verify_missing_{label}"
            missing_path = missing_dir / f"{mod_name}.py"
            before_path = list(sys.path)
            try:
                mod._load_module_from_path(
                    mod_name, missing_path, search_dirs=(missing_search,)
                )
            except ModuleNotFoundError as exc:
                assert isinstance(exc, ImportError)
                assert exc.name == mod_name
                assert str(exc) == f"No module named '{mod_name}'", (label, str(exc))
            else:
                raise AssertionError(f"{label}: expected ModuleNotFoundError")
            assert sys.path == before_path, f"{label}: sys.path mutated"
            assert mod_name not in sys.modules, f"{label}: sys.modules polluted"
        """
    )
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            driver,
            str(REPO_ROOT),
            str(missing_dir),
            str(missing_search),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout


def test_resolve_prerequisite_epic_dirs_without_sys_path(tmp_path: Path) -> None:
    """resolve_prerequisite_epic_dirs loads co-located sync_task_status without relying on sys.path."""
    wt_a = tmp_path / "wt_a"
    wt_b = tmp_path / "wt_b"
    _copy_kit_tree(wt_a)
    _copy_kit_tree(wt_b)

    repo = tmp_path / "repo"
    prereq_dir = repo / ".devtool" / "epic" / "prereq_dir_name"
    prereq_dir.mkdir(parents=True)
    (prereq_dir / "prereq_dir_name.md").write_text(
        "# Prereq Epic\n\n- **Epic**: `custom-prereq-slug`\n",
        encoding="utf-8",
    )
    current_dir = repo / ".devtool" / "epic" / "current_epic"
    current_dir.mkdir(parents=True)
    hld_text = "# Current Epic\n\n- **Depends on epic**: custom-prereq-slug\n"
    (current_dir / "current_epic.md").write_text(hld_text, encoding="utf-8")

    driver = textwrap.dedent(
        """\
        import importlib.util
        import sys
        from pathlib import Path

        wt_a = Path(sys.argv[1]).resolve()
        wt_b = Path(sys.argv[2]).resolve()
        repo = Path(sys.argv[3]).resolve()
        rel = Path("skills/dev-implementation/resources/scripts")

        def load(name: str, path: Path):
            spec = importlib.util.spec_from_file_location(name, path)
            assert spec is not None and spec.loader is not None
            mod = importlib.util.module_from_spec(spec)
            sys.modules[name] = mod
            spec.loader.exec_module(mod)
            return mod

        # Seed a stale sync_task_status from wt_a.
        load("sync_task_status", wt_a / rel / "sync_task_status.py")
        # Load task_contract from wt_b and drop wt_b's scripts dir from sys.path.
        tc_b = load("task_contract_b", wt_b / rel / "task_contract.py")
        scripts_b = str((wt_b / rel).resolve())
        sys.path[:] = [p for p in sys.path if p != scripts_b and str(wt_a) not in p]
        before_path = list(sys.path)

        hld_text = (repo / ".devtool" / "epic" / "current_epic" / "current_epic.md").read_text(encoding="utf-8")
        dirs, errors = tc_b.resolve_prerequisite_epic_dirs(repo, hld_text, "current_epic")
        assert errors == [], errors
        assert dirs == ["prereq_dir_name"], dirs
        assert sys.path == before_path, f"sys.path leaked: {sys.path}"
        loaded_sync = sys.modules["sync_task_status"]
        assert Path(loaded_sync.__file__).resolve().is_relative_to(wt_b), loaded_sync.__file__
        """
    )
    proc = subprocess.run(
        [sys.executable, "-c", driver, str(wt_a), str(wt_b), str(repo)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout


def test_hold_back_rejects_symlink_target(tmp_path: Path) -> None:
    """_resolve_hold_back_targets and red --hold-back reject symlink targets without replacing them."""
    repo = tmp_path / "repo"
    _init_repo(repo)
    real_file = repo / "real.txt"
    real_file.write_text("original\n", encoding="utf-8")
    file_link = repo / "link.txt"
    file_link.symlink_to(real_file)
    broken_link = repo / "broken.txt"
    broken_link.symlink_to(repo / "missing.txt")
    sub_dir = repo / "sub"
    sub_dir.mkdir()
    dir_link = repo / "dirlink"
    dir_link.symlink_to(sub_dir)
    task_path = repo / ".devtool" / "epic" / "demo" / "task_01_sym.md"
    _write_task_file(
        task_path,
        allowed_lines=["link.txt"],
        red_cmd="python3 -c 'raise SystemExit(1)'",
        red_expect="exit 1",
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "base with symlinks")

    rtc = _load_module("run_task_checks_symlink_test", RUN_TASK_CHECKS)
    for name in ("link.txt", "broken.txt", "dirlink"):
        try:
            rtc._resolve_hold_back_targets(repo, [name])
        except rtc.ContractError as exc:
            assert "symlink" in str(exc).lower(), (name, str(exc))
        else:
            raise AssertionError(f"Expected ContractError for symlink {name}")

    proc = subprocess.run(
        [
            sys.executable,
            str(RUN_TASK_CHECKS),
            "red",
            str(task_path),
            "--hold-back",
            "link.txt",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "symlink" in proc.stderr.lower()
    assert os.path.islink(file_link)
    assert real_file.read_text(encoding="utf-8") == "original\n"
