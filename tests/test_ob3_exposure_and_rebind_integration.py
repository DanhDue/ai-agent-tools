"""Integration tests for Batch 3 Task 01: exposure profile masking and receipt rebind.

Covers BDD scenarios:
- OB3-HP-01
- OB3-EC-01
"""

from __future__ import annotations

from collections.abc import Mapping
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any
from unittest.mock import patch

import vint_support

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECK_EXPOSURE_SCRIPT = REPO_ROOT / "scripts" / "check_exposure.py"
ALLOWLIST = REPO_ROOT / "scripts" / "exposure_allowlist.json"
RUN_TASK_CHECKS_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "dev-implementation"
    / "resources"
    / "scripts"
    / "run_task_checks.py"
)
VERIFY_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "quality_check"
    / "resources"
    / "scripts"
    / "verify_polyglot_registry.py"
)

SYNTHETIC_PROFILE = "synthprofile"
_AMBIENT_GIT_VARS: tuple[str, ...] = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
vpr: Any = vint_support.load_script_module("verify_polyglot_registry")


def _make_hermetic_env(home_dir: Path) -> dict[str, str]:
    home_dir.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    env.update(
        {
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CEILING_DIRECTORIES": str(home_dir.parent),
            "HOME": str(home_dir),
            "REAL_HOME": str(home_dir),
            "D3NEXUS_HEAVY_QUALITY_SLOTS": "0",
            "GIT_AUTHOR_NAME": "OB3 Test",
            "GIT_AUTHOR_EMAIL": "ob3@example.com",
            "GIT_COMMITTER_NAME": "OB3 Test",
            "GIT_COMMITTER_EMAIL": "ob3@example.com",
        }
    )
    return env


def _git(repo: Path, env: Mapping[str, str], *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
        env=dict(env),
    )
    return proc.stdout.strip()


def _write_and_commit(
    repo: Path,
    env: Mapping[str, str],
    files: Mapping[str, str],
    message: str,
) -> str:
    for rel_path, content in files.items():
        target = repo / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", message)
    return _git(repo, env, "rev-parse", "HEAD")


def _run_cli(
    script: Path,
    args: list[str],
    *,
    cwd: Path,
    env: Mapping[str, str],
) -> subprocess.CompletedProcess[str]:
    cli_env = dict(env)
    cli_env.pop("PYTEST_CURRENT_TEST", None)
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=False,
        env=cli_env,
        timeout=120,
    )


def _setup_certified_repo(
    repo: Path, env: Mapping[str, str]
) -> tuple[str, dict[str, Any], Path]:
    base_branch = "develop"
    epic_slug = "demo"
    _git(repo, env, "init", "-q", "-b", base_branch)

    registry = {
        "schema_version": 1,
        "providers": [
            {
                "id": "python-core",
                "skill": "d3nexus:python-quality-check",
                "required": True,
                "profiles": ["pr", "epic", "release"],
            }
        ],
    }
    manifest = {
        "schema_version": 1,
        "capabilities": {
            "architecture": [sys.executable, "-c", "print('arch ok')"],
            "test": [sys.executable, "-c", "print('test ok')"],
        },
        "profiles": {
            "pr": ["test"],
            "epic": ["architecture", "test"],
            "release": ["architecture", "test"],
        },
    }
    ticks = "`" * 3
    base_files = {
        ".gitignore": ".devtool/state/\n.devtool/logs/\nbuild/\n",
        "src/app.py": "VALUE = 1\n",
        "tests/test_app.py": "# [DEMO-HP-01]\ndef test_demo_hp_01() -> None:\n    assert True\n",
        ".agents/quality/check_quality.json": json.dumps(registry, indent=2) + "\n",
        ".agents/quality/python-quality.json": json.dumps(manifest, indent=2) + "\n",
        ".devtool/GATE_LEDGER.md": "# Gate Ledger\n\n- Gate 1: PASS\n",
        f".devtool/epic/{epic_slug}/{epic_slug}.md": (
            f"# {epic_slug}\n\nIntegration test roots: tests\n\n"
            "Integration results: true -> build/demo.xml\n"
        ),
        f".devtool/epic/{epic_slug}/bdd_scenarios.md": (
            f"# Scenarios\n\n{ticks}gherkin\n"
            "Scenario: [DEMO-HP-01] [Tier C - Integration] Demo\n"
            "  Given a demo\n"
            f"{ticks}\n"
        ),
        f".devtool/epic/{epic_slug}/task_01_{epic_slug}.md": (
            '---\nid: "task_01_demo"\nstatus: "done"\n---\n\n'
            "# Task 01\n\n## Requirement Analysis\n\nInitial task body.\n"
        ),
    }
    _write_and_commit(repo, env, base_files, "Base commit")
    _git(repo, env, "checkout", "-q", "-b", f"epic/{epic_slug}")
    sha1 = _write_and_commit(
        repo, env, {"src/app.py": "VALUE = 2\n"}, "[DEMO] Implement feature"
    )
    reg_file = repo / ".agents" / "quality" / "check_quality.json"
    exec_proc = _run_cli(
        VERIFY_SCRIPT,
        [str(reg_file), "--profile", "epic", "--execute", "--base-ref", base_branch],
        cwd=repo,
        env=env,
    )
    exec_rc = exec_proc.returncode
    assert exec_rc == 0, exec_proc.stdout + exec_proc.stderr
    with patch.dict(os.environ, env):
        vint_support.write_proof_receipt(repo, base=base_branch)
    mark_proc = _run_cli(
        VERIFY_SCRIPT,
        ["--mark-gate4-complete", "--base-ref", base_branch],
        cwd=repo,
        env=env,
    )
    mark_rc = mark_proc.returncode
    assert mark_rc == 0, mark_proc.stdout + mark_proc.stderr
    receipt_path = repo / "build" / "quality" / "gate4_receipt.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert receipt["gate4_complete"] is True
    assert receipt["verified_code_sha"] == sha1
    return sha1, receipt, receipt_path


def test_ob3_hp_01_output_tail_masking_and_disposition_rebind(
    tmp_path: Path,
) -> None:
    """[OB3-HP-01] [Tier C - Integration] output_tail masks host profile names while output_sha256 hashes raw bytes and rebind accepts disposition records."""
    home = tmp_path / "home"
    (home / "antigravity_homes" / SYNTHETIC_PROFILE).mkdir(parents=True)
    env = _make_hermetic_env(home)

    # Part 1: run_task_checks masks profile folder names in output_tail, preserving raw output_sha256.
    rtc_repo = tmp_path / "rtc_repo"
    rtc_repo.mkdir()
    _git(rtc_repo, env, "init", "-q", "-b", "main")
    raw_line = f"/tmp/home/antigravity_homes/{SYNTHETIC_PROFILE}/session.log\n"
    epic_dir = ".devtool/epic/demo"
    task_rel = f"{epic_dir}/task_01_demo.md"
    cmd = f"printf '/tmp/home/antigravity_homes/{SYNTHETIC_PROFILE}/session.log\\n'"
    _write_and_commit(
        rtc_repo,
        env,
        {
            f"{epic_dir}/demo.en.md": "# Demo\n",
            f"{epic_dir}/bdd_scenarios.en.md": "# Scenarios\n",
            task_rel: (
                "# Task 1\n\n## Files\n\nAllowed files:\n- `feature.txt` (new)\n\n"
                "## Verification\n\n"
                "| ID | Phase | Command | Expect | Needs |\n"
                "|---|---|---|---|---|\n"
                f"| V1 | GREEN | `{cmd}` | exit 0 | — |\n\n"
                "## Definition of Done\n\n- [ ] done (V1)\n"
            ),
        },
        "init demo epic",
    )

    proc = _run_cli(
        RUN_TASK_CHECKS_SCRIPT,
        ["verify", task_rel],
        cwd=rtc_repo,
        env=env,
    )
    proc_rc = proc.returncode
    assert proc_rc == 0, proc.stdout + proc.stderr
    evidence_path = rtc_repo / epic_dir / "evidence" / "task_01_demo.json"
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    v1_row = next(r for r in evidence["runs"]["verify"]["rows"] if r["id"] == "V1")
    expected_masked = "/tmp/home/antigravity_homes/<profile>/session.log"
    expected_sha = hashlib.sha256(raw_line.encode("utf-8")).hexdigest()
    assert v1_row["output_tail"] == [expected_masked]
    assert SYNTHETIC_PROFILE not in "\n".join(v1_row["output_tail"])
    assert v1_row["output_sha256"] == expected_sha

    # Ensure importing check_exposure in run_task_checks does not leave scripts/ on sys.path.
    rtc_dir = str(RUN_TASK_CHECKS_SCRIPT.parent)
    probe_code = (
        f"import sys; sys.path.insert(0, {rtc_dir!r}); "
        "import run_task_checks as rtc; "
        "before = list(sys.path); "
        f"res = rtc._mask_output_tail(['{raw_line.strip()}']); "
        "after = list(sys.path); "
        f"assert res == [{expected_masked!r}], res; "
        "assert after == before, (before, after)"
    )
    probe = subprocess.run(
        [sys.executable, "-c", probe_code],
        cwd=str(rtc_repo),
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    probe_rc = probe.returncode
    assert probe_rc == 0, probe.stdout + probe.stderr

    # Part 2: verify_polyglot_registry accepts review_observation_dispositions.jsonl on rebind.
    expected_pattern = ".devtool/epic/<slug>/review_observation_dispositions.jsonl"
    assert expected_pattern in vpr.REBIND_ALLOWED_METADATA_PATTERNS
    assert (
        vpr._is_rebind_allowed_metadata_path(
            ".devtool/epic/demo/review_observation_dispositions.jsonl"
        )
        is True
    )
    assert (
        vpr._is_rebind_allowed_metadata_path(
            ".devtool/epic/demo/sub/review_observation_dispositions.jsonl"
        )
        is False
    )

    rebind_repo = tmp_path / "rebind_repo"
    rebind_repo.mkdir()
    sha1, receipt, receipt_path = _setup_certified_repo(rebind_repo, env)
    disp_rel = ".devtool/epic/demo/review_observation_dispositions.jsonl"
    sha2 = _write_and_commit(
        rebind_repo,
        env,
        {disp_rel: '{"id": "F1", "disposition": "accepted"}\n'},
        "[DEMO] Record review observation dispositions",
    )
    rebind_proc = _run_cli(
        VERIFY_SCRIPT,
        ["--rebind-if-code-unchanged", "--base-ref", "develop"],
        cwd=rebind_repo,
        env=env,
    )
    rebind_rc = rebind_proc.returncode
    assert rebind_rc == 0, rebind_proc.stdout + rebind_proc.stderr
    payload = json.loads(rebind_proc.stdout)
    assert payload["status"] == "PASS"
    assert payload["rebound"] is True
    assert payload["repository_sha"] == sha2
    assert payload["verified_code_sha"] == sha1
    assert payload["code_tree_sha"] == receipt["code_tree_sha"]
    assert payload["changed_metadata_files"] == [disp_rel]
    persisted = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert persisted["repository_sha"] == sha2
    assert persisted["verified_code_sha"] == sha1
    assert persisted["gate4_complete"] is True


def test_ob3_ec_01_check_exposure_diff_scoped_e3(tmp_path: Path) -> None:
    """[OB3-EC-01] [Tier C - Integration] check_exposure keeps baseline E3 as WARN and fails on newly added diff/staged lines including ++ prefixes."""
    home = tmp_path / "home"
    (home / "antigravity_homes" / SYNTHETIC_PROFILE).mkdir(parents=True)
    env = _make_hermetic_env(home)

    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, env, "init", "-q", "-b", "develop")
    _write_and_commit(
        repo,
        env,
        {
            "baseline.txt": f"historical owner {SYNTHETIC_PROFILE}\n",
            "notes.txt": "line one\nline two\n",
        },
        "baseline commit",
    )
    _git(repo, env, "checkout", "-q", "-b", "feature/ob3")

    # 1. Default mode keeps historical E3 as WARN and exits 0.
    base_run = _run_cli(
        CHECK_EXPOSURE_SCRIPT,
        ["--root", str(repo), "--allowlist", str(ALLOWLIST)],
        cwd=tmp_path,
        env=env,
    )
    base_rc = base_run.returncode
    assert base_rc == 0, base_run.stdout + base_run.stderr
    assert (
        "WARN E3 1 tracked files name a host profile directory"
        in base_run.stdout.splitlines()
    )
    assert SYNTHETIC_PROFILE not in base_run.stdout + base_run.stderr

    # 2. Staged file whose PATH contains the profile name but added content is clean passes.
    path_only = repo / SYNTHETIC_PROFILE / "clean.txt"
    path_only.parent.mkdir(parents=True)
    path_only.write_text("clean content only\n", encoding="utf-8")
    _git(repo, env, "add", str(path_only))
    path_only_run = _run_cli(
        CHECK_EXPOSURE_SCRIPT,
        ["--root", str(repo), "--allowlist", str(ALLOWLIST), "--staged"],
        cwd=tmp_path,
        env=env,
    )
    path_only_rc = path_only_run.returncode
    assert path_only_rc == 0, path_only_run.stdout + path_only_run.stderr
    assert SYNTHETIC_PROFILE not in path_only_run.stdout + path_only_run.stderr

    # 3. Staged lines with "++ <profile>" (rendered as "+++ <profile>") and normal added line fail with E3.
    plus_file = repo / "added.txt"
    plus_file.write_text(f"++ {SYNTHETIC_PROFILE}\n", encoding="utf-8")
    notes_file = repo / "notes.txt"
    notes_file.write_text(
        f"line one\nline two\nowner {SYNTHETIC_PROFILE}\n", encoding="utf-8"
    )
    _git(repo, env, "add", "added.txt", "notes.txt")
    staged_run = _run_cli(
        CHECK_EXPOSURE_SCRIPT,
        ["--root", str(repo), "--allowlist", str(ALLOWLIST), "--staged"],
        cwd=tmp_path,
        env=env,
    )
    staged_rc = staged_run.returncode
    assert staged_rc == 1, staged_run.stdout + staged_run.stderr
    staged_lines = staged_run.stdout.splitlines()
    assert "added.txt:1 E3" in staged_lines
    assert "notes.txt:3 E3" in staged_lines
    assert SYNTHETIC_PROFILE not in staged_run.stdout + staged_run.stderr

    # 4. Committing and running --base develop also fails with E3 on the branch diff.
    _git(repo, env, "commit", "-q", "-m", "add profile lines")
    diff_run = _run_cli(
        CHECK_EXPOSURE_SCRIPT,
        ["--root", str(repo), "--allowlist", str(ALLOWLIST), "--base", "develop"],
        cwd=tmp_path,
        env=env,
    )
    diff_rc = diff_run.returncode
    assert diff_rc == 1, diff_run.stdout + diff_run.stderr
    diff_lines = diff_run.stdout.splitlines()
    assert "added.txt:1 E3" in diff_lines
    assert "notes.txt:3 E3" in diff_lines
    assert SYNTHETIC_PROFILE not in diff_run.stdout + diff_run.stderr

    # 5. Combining --staged and --base exits with usage error 2.
    both_run = _run_cli(
        CHECK_EXPOSURE_SCRIPT,
        [
            "--root",
            str(repo),
            "--allowlist",
            str(ALLOWLIST),
            "--staged",
            "--base",
            "develop",
        ],
        cwd=tmp_path,
        env=env,
    )
    both_rc = both_run.returncode
    assert both_rc == 2
