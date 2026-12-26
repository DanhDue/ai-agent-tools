"""Tier C integration tests for read-only post-merge advisor (`scripts/tune_lifecycle.py`).

Covers BDD scenarios:
- LFWH-HP-05: Comprehension Drift hotspot detection and ADR 0002 two-round telemetry without repo mutation
- LFWH-EC-05: Empty or pre-ADR-0002 repositories and unconditional *.vi.md isolation
- LFWH-ST-04: HOLD -> TIGHTEN transition on unbacked_oppose_rate > 20% and Round 2 [NEW_REGRESSION]
- LFWH-AR-03: Strictly read-only execution on read-only repository directories without PermissionError

Every test repository and environment lives strictly inside `tmp_path` with `HOME`, `REAL_HOME`,
and `GIT_CONFIG_GLOBAL=/dev/null` isolated from the host.
"""

from __future__ import annotations

import builtins
import json
import os
import stat
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

KIT_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = KIT_ROOT / "scripts"
TUNE_SCRIPT = SCRIPTS_DIR / "tune_lifecycle.py"
AMBIENT_GIT_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


@pytest.fixture(autouse=True)
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep git configuration and home directories isolated inside `tmp_path`."""
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    for var in AMBIENT_GIT_VARS:
        monkeypatch.delenv(var, raising=False)


def _clean_env(tmp_home: Path | None = None) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in AMBIENT_GIT_VARS}
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    if tmp_home is not None:
        env["HOME"] = str(tmp_home)
        env["REAL_HOME"] = str(tmp_home)
    return env


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(repo), *args],
        env=_clean_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, f"git {' '.join(args)} failed:\n{done.stderr}"
    return done.stdout.strip()


def _init_repo(repo: Path, *, initial_commit: bool = True) -> Path:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Test Author")
    _git(repo, "config", "user.email", "test@example.com")
    if initial_commit:
        _commit_files(
            repo,
            "[INIT] Seed repository",
            {
                "README.md": "# Demo Repo\n",
                "scripts/hot_engine.py": "def run() -> int:\n    return 0\n",
                "scripts/documented_mod.py": "def helper() -> int:\n    return 0\n",
            },
        )
    return repo


def _commit_files(repo: Path, message: str, files: Mapping[str, str]) -> str:
    for rel_path, content in files.items():
        target = repo / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    _git(repo, "add", "--", *files.keys())
    _git(repo, "commit", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _run_cli(
    *args: str, cwd: Path | None = None, tmp_home: Path | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TUNE_SCRIPT), *args],
        cwd=str(cwd) if cwd is not None else str(KIT_ROOT),
        env=_clean_env(tmp_home),
        capture_output=True,
        text=True,
        check=False,
    )


def _render_round(
    *,
    number: int,
    position: str | None = "concerns",
    status: str | None = "completed",
    findings: Sequence[tuple[str, str, str, str]] = (),
    extra_body: str = "",
    raw_output: str | None = None,
) -> str:
    lines = [f"## Round {number}", ""]
    if status is not None:
        lines.append(f"- **Status**: {status}")
    lines.append("- **CLI**: codex")
    lines.append("- **Model**: gpt-5-5")
    if position is not None:
        lines.append(f"- **Position**: {position}")
    lines.append("- **Strongest-Objection**: check edge transitions")
    lines.append("- **Verdict**: PASS")
    if extra_body:
        lines += ["", extra_body]
    if findings:
        lines += [
            "",
            "| # | Severity | Location | Finding | Decision |",
            "|---|----------|----------|---------|----------|",
        ]
        for idx, (sev, loc, desc, decision) in enumerate(findings, start=1):
            lines.append(f"| {idx} | {sev} | `{loc}` | {desc} | {decision} |")
    if raw_output is not None:
        lines += ["", "Raw output:", raw_output]
    return "\n".join(lines) + "\n"


def _set_tree_readonly(root: Path, paths: Sequence[Path]) -> list[tuple[Path, int]]:
    saved: list[tuple[Path, int]] = []
    files: list[Path] = []
    dirs: list[Path] = []
    for base in paths:
        if not base.exists():
            continue
        if base.is_file():
            files.append(base)
        else:
            dirs.append(base)
            for item in base.rglob("*"):
                if item.is_dir():
                    dirs.append(item)
                else:
                    files.append(item)
    for fpath in files:
        mode = stat.S_IMODE(fpath.stat().st_mode)
        saved.append((fpath, mode))
        os.chmod(fpath, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
    # Lock deepest directories first so child chmod succeeds
    for dpath in sorted(dirs, key=lambda p: len(p.parts), reverse=True):
        mode = stat.S_IMODE(dpath.stat().st_mode)
        saved.append((dpath, mode))
        os.chmod(
            dpath,
            stat.S_IRUSR
            | stat.S_IXUSR
            | stat.S_IRGRP
            | stat.S_IXGRP
            | stat.S_IROTH
            | stat.S_IXOTH,
        )
    root_mode = stat.S_IMODE(root.stat().st_mode)
    saved.append((root, root_mode))
    os.chmod(
        root,
        stat.S_IRUSR
        | stat.S_IXUSR
        | stat.S_IRGRP
        | stat.S_IXGRP
        | stat.S_IROTH
        | stat.S_IXOTH,
    )
    return saved


def _restore_modes(saved: Sequence[tuple[Path, int]]) -> None:
    # Restore shallowest directories first so children become writable
    for path, mode in sorted(saved, key=lambda item: len(item[0].parts)):
        if path.exists():
            os.chmod(path, mode)


def test_lfwh_hp_05_tune_identifies_comprehension_drift_and_adr0002_telemetry(
    tmp_path: Path,
) -> None:
    """[LFWH-HP-05] [Tier C - Integration] d3nexus tune identifies Comprehension Drift hotspots and computes ADR 0002 two-round telemetry without mutating the repository."""
    import tune_lifecycle

    repo = _init_repo(tmp_path / "hp05_repo")
    ledger_lines = [
        "# Project Ledger",
        "",
        "## Completed Epics",
        "- **[2026-12-10] `alpha_one`**: Shipped alpha",
        "- **[2026-12-11] `beta_two`**: Shipped beta",
        "- **[2026-12-12] `gamma_three`**: Shipped gamma",
        "- **[2026-12-13] `delta_four`**: Shipped delta",
    ]
    _commit_files(
        repo,
        "[ALPHA_ONE] Update hot engine and superpowers plan",
        {
            "scripts/hot_engine.py": "def run() -> int:\n    return 1\n",
            "scripts/documented_mod.py": "def helper() -> int:\n    return 1\n",
            "tests/test_hot_engine.py": "def test_one() -> None:\n    assert True\n",
            "docs/superpowers/plans/2026-12-10-alpha.md": "# Plan\n",
        },
    )
    _commit_files(
        repo,
        "[BETA_TWO] Update hot engine again",
        {
            "scripts/hot_engine.py": "def run() -> int:\n    return 2\n",
            "scripts/documented_mod.py": "def helper() -> int:\n    return 2\n",
            "tests/test_hot_engine.py": "def test_two() -> None:\n    assert True\n",
        },
    )
    _commit_files(
        repo,
        "[GAMMA_THREE] Third edit to hot engine without docs",
        {
            "scripts/hot_engine.py": "def run() -> int:\n    return 3\n",
            "tests/test_hot_engine.py": "def test_three() -> None:\n    assert True\n",
        },
    )
    _commit_files(
        repo,
        "[DELTA_FOUR] Update documented module with docs",
        {
            "scripts/documented_mod.py": "def helper() -> int:\n    return 4\n",
            "docs/architecture.md": "# Architecture\nUpdated helper.\n",
            "tests/test_hot_engine.py": "def test_four() -> None:\n    assert True\n",
        },
    )

    two_round_review = (
        _render_round(
            number=1,
            position="concerns",
            findings=(
                ("Important", "scripts/hot_engine.py:1", "Tighten check", "fix"),
            ),
            raw_output="```text\n- **Position**: oppose\n```\n- **Position**: oppose\n",
        )
        + "\n"
        + _render_round(number=2, position="concerns")
    )
    task_full = '---\nid: "task_01"\nreview_tier: "full"\n---\n# Task 01\n'
    task_std = '---\nid: "task_02"\nreview_tier: "standard"\n---\n# Task 02\n'
    audit_jsonl = (
        json.dumps(
            {
                "task_id": "task_01",
                "category": "NON_BLOCKING_OBSERVATION",
                "note": "Consider renaming local helper",
            }
        )
        + "\n"
        + json.dumps({"task_id": "task_02", "category": "BLOCKING", "note": "Fix bug"})
        + "\n"
    )
    _commit_files(
        repo,
        "[LEDGER] Record landed epics and review logs",
        {
            ".devtool/PROJECT_LEDGER.md": "\n".join(ledger_lines) + "\n",
            ".devtool/epic/alpha_one/review_results.md": two_round_review,
            ".devtool/epic/beta_two/review_results.md": two_round_review,
            ".devtool/epic/gamma_three/review_results.md": two_round_review,
            ".devtool/epic/alpha_one/task_01.md": task_full,
            ".devtool/epic/alpha_one/task_02.md": task_std,
            ".devtool/epic/alpha_one/review_audit_notes.jsonl": audit_jsonl,
        },
    )

    rc, report = tune_lifecycle.run_tune(repo, max_epics=4, drift_threshold=3)
    assert rc == 0
    assert report["status"] == "attention"
    assert report["epics_analyzed"] == 4
    assert [h["path"] for h in report["drift_hotspots"]] == ["scripts/hot_engine.py"]
    assert report["drift_hotspots"][0]["epics_touched"] == 3
    assert report["drift_hotspots"][0]["doc_updates"] == 0
    assert report["review_telemetry"]["epics_sampled"] == 3
    assert report["review_telemetry"]["avg_code_rounds"] <= 2.0
    assert report["review_telemetry"]["unbacked_oppose_rate"] == 0.0
    assert report["review_telemetry"]["round2_new_regressions"] == 0
    assert report["task_reviewer"]["total_tasks"] == 2
    assert report["task_reviewer"]["full_review_tasks"] == 1
    assert report["task_reviewer"]["non_blocking_observations"] == 1
    assert len(report["recommendations"]) == 1
    assert report["recommendations"][0]["action"] == "TIGHTEN"
    assert report["recommendations"][0]["area"] == "comprehension_drift"

    proc = _run_cli("--repo", str(repo), "--epics", "4", "--drift-threshold", "3")
    assert proc.returncode == 0, proc.stderr
    assert _git(repo, "status", "--porcelain", "-uall") == ""
    assert "scripts/hot_engine.py" in proc.stdout
    assert "3" in proc.stdout
    assert "scripts/documented_mod.py" not in proc.stdout
    assert "avg_code_rounds" in proc.stdout
    assert "unbacked_oppose_rate" in proc.stdout
    last_line = proc.stdout.strip().splitlines()[-1]
    assert last_line.startswith(
        "TUNE: status=attention epics_analyzed=4 drift_hotspots=1"
    )
    assert last_line == (
        "TUNE: status=attention epics_analyzed=4 drift_hotspots=1 recommendations=1"
    )


def test_lfwh_ec_05_tune_handles_empty_and_pre_adr0002_repos_and_skips_vi_md(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[LFWH-EC-05] [Tier C - Integration] d3nexus tune handles empty or pre-ADR-0002 repositories gracefully and skips *.vi.md files."""
    import tune_lifecycle

    # (a) Empty git repository with zero commits
    empty_repo = _init_repo(tmp_path / "empty_repo", initial_commit=False)
    empty_proc = _run_cli("--repo", str(empty_repo), "--json")
    assert empty_proc.returncode == 0, empty_proc.stderr
    empty_data = json.loads(empty_proc.stdout)
    assert empty_data["status"] == "ok"
    assert empty_data["epics_analyzed"] == 0
    assert empty_data["drift_hotspots"] == []
    assert empty_data["recommendations"] == []
    assert (
        empty_data["summary"]
        == "TUNE: status=ok epics_analyzed=0 drift_hotspots=0 recommendations=0"
    )
    assert (
        "TUNE: status=ok epics_analyzed=0 drift_hotspots=0 recommendations=0"
        in empty_proc.stdout
    )

    # (b) Legacy pre-Position review file + *.vi.md mirror files that must NEVER be opened
    legacy_repo = _init_repo(tmp_path / "legacy_repo")
    legacy_review = _render_round(
        number=1,
        position=None,
        findings=(("Minor", "scripts/hot_engine.py:1", "Legacy note", "ok"),),
    )
    vi_review_content = _render_round(number=1, position="oppose")
    vi_task_content = '---\nid: "task_99"\nreview_tier: "full"\n---\n'
    _commit_files(
        legacy_repo,
        "[LEGACY] Add pre-ADR-0002 review and vi mirrors",
        {
            ".devtool/epic/legacy_epic/review_results.md": legacy_review,
            ".devtool/epic/legacy_epic/review_results.vi.md": vi_review_content,
            ".devtool/epic/legacy_epic/task_01.vi.md": vi_task_content,
            "docs/guide.vi.md": "# Huong dan\n",
        },
    )

    opened_paths: list[str] = []
    real_open = builtins.open

    def tracking_open(file: Any, *args: Any, **kwargs: Any) -> Any:
        opened_paths.append(str(file))
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", tracking_open)
    rc, legacy_data = tune_lifecycle.run_tune(legacy_repo)
    monkeypatch.undo()

    assert rc == 0
    assert not any(p.lower().endswith(".vi.md") for p in opened_paths), opened_paths
    assert legacy_data["status"] == "ok"
    assert legacy_data["epics_analyzed"] == 0
    assert legacy_data["drift_hotspots"] == []
    assert legacy_data["review_telemetry"]["epics_sampled"] == 0
    assert legacy_data["task_reviewer"]["total_tasks"] == 0
    assert (
        legacy_data["summary"]
        == "TUNE: status=ok epics_analyzed=0 drift_hotspots=0 recommendations=0"
    )

    # Also verify CLI subprocess never opens 0o000 *.vi.md files
    vi_files = [
        legacy_repo / ".devtool/epic/legacy_epic/review_results.vi.md",
        legacy_repo / ".devtool/epic/legacy_epic/task_01.vi.md",
        legacy_repo / "docs/guide.vi.md",
    ]
    for vf in vi_files:
        os.chmod(vf, 0)
    try:
        cli_proc = _run_cli("--repo", str(legacy_repo), "--json")
        assert cli_proc.returncode == 0, cli_proc.stderr
        cli_data = json.loads(cli_proc.stdout)
        assert cli_data["drift_hotspots"] == []
        assert (
            cli_data["summary"]
            == "TUNE: status=ok epics_analyzed=0 drift_hotspots=0 recommendations=0"
        )
    finally:
        for vf in vi_files:
            os.chmod(vf, stat.S_IRUSR | stat.S_IWUSR)


def test_lfwh_st_04_tune_transitions_hold_to_tighten_on_oppose_rate_and_round2_regressions(
    tmp_path: Path,
) -> None:
    """[LFWH-ST-04] [Tier C - Integration] d3nexus tune transitions recommendation from HOLD to TIGHTEN when unbacked oppose rate exceeds 20% or a Round 2 regression appears."""
    import tune_lifecycle

    repo = _init_repo(tmp_path / "st04_repo")
    slugs = [f"epic_{i}" for i in range(1, 6)]
    ledger_lines = ["# Project Ledger", ""]
    review_files: dict[str, str] = {}

    for idx, slug in enumerate(slugs, start=1):
        ledger_lines.append(f"- **[2026-12-1{idx}] `{slug}`**: Landed {slug}")
        _commit_files(
            repo,
            f"[{slug.upper()}] Add module {idx}",
            {f"scripts/mod_{idx}.py": f"VALUE = {idx}\n"},
        )
        # Epic 1 has a BACKED oppose (has a Critical table row) -> 0 unbacked oppose
        if idx == 1:
            review_files[f".devtool/epic/{slug}/review_results.md"] = (
                _render_round(
                    number=1,
                    position="oppose",
                    findings=(
                        ("Critical", f"scripts/mod_{idx}.py:1", "Null deref", "fix"),
                    ),
                )
                + "\n"
                + _render_round(number=2, position="approve")
            )
        else:
            review_files[f".devtool/epic/{slug}/review_results.md"] = _render_round(
                number=1, position="concerns"
            )

    review_files[".devtool/PROJECT_LEDGER.md"] = "\n".join(ledger_lines) + "\n"
    _commit_files(repo, "[LEDGER] Initial clean review records", review_files)

    # Initial state: HOLD / ok with zero TIGHTEN recommendations
    init_proc = _run_cli("--repo", str(repo), "--epics", "5", "--json")
    assert init_proc.returncode == 0, init_proc.stderr
    init_data = json.loads(init_proc.stdout)
    assert init_data["status"] == "ok"
    assert init_data["stance"] == "HOLD"
    assert init_data["review_telemetry"]["epics_sampled"] == 5
    assert init_data["review_telemetry"]["unbacked_oppose_rate"] == 0.0
    assert init_data["review_telemetry"]["round2_new_regressions"] == 0
    assert [r for r in init_data["recommendations"] if r["action"] == "TIGHTEN"] == []
    assert (
        init_data["summary"]
        == "TUNE: status=ok epics_analyzed=5 drift_hotspots=0 recommendations=0"
    )

    # Transition: 2 of 5 epics gain unbacked oppose (40% > 20%) + 1 Round 2 [NEW_REGRESSION]
    # Also include prose "[Critical]" tag on epic_2 and Round 1 [NEW_REGRESSION] on epic_5
    # to confirm strict table-row Critical matching and Round >= 2 regression filtering.
    _commit_files(
        repo,
        "[LEDGER] Add unbacked oppose and Round 2 regression",
        {
            ".devtool/epic/epic_2/review_results.md": _render_round(
                number=1,
                position="oppose",
                extra_body="Prose mentions [Critical] concern without table row.",
                findings=(
                    ("Important", "scripts/mod_2.py:1", "Style debate", "defer"),
                ),
            ),
            ".devtool/epic/epic_3/review_results.md": _render_round(
                number=1,
                position="oppose",
                findings=(("Minor", "scripts/mod_3.py:1", "Naming nit", "defer"),),
            ),
            ".devtool/epic/epic_4/review_results.md": (
                _render_round(number=1, position="concerns")
                + "\n"
                + _render_round(
                    number=2,
                    position="concerns",
                    findings=(
                        (
                            "Important",
                            "scripts/mod_4.py:1",
                            "[NEW_REGRESSION] Broken state lock symmetry",
                            "fix",
                        ),
                    ),
                )
            ),
            ".devtool/epic/epic_5/review_results.md": _render_round(
                number=1,
                position="concerns",
                findings=(
                    (
                        "Important",
                        "scripts/mod_5.py:1",
                        "[NEW_REGRESSION] Should not count in Round 1",
                        "fix",
                    ),
                ),
            ),
        },
    )

    after_proc = _run_cli("--repo", str(repo), "--epics", "5", "--json")
    assert after_proc.returncode == 0, after_proc.stderr
    after_data = json.loads(after_proc.stdout)
    assert after_data["status"] == "attention"
    assert after_data["stance"] == "TIGHTEN"
    assert after_data["review_telemetry"]["unbacked_oppose_count"] == 2
    assert after_data["review_telemetry"]["unbacked_oppose_rate"] == pytest.approx(0.4)
    assert after_data["review_telemetry"]["round2_new_regressions"] == 1
    tighten_areas = {
        r["area"] for r in after_data["recommendations"] if r["action"] == "TIGHTEN"
    }
    assert {"unbacked_oppose_rate", "round2_new_regressions"}.issubset(tighten_areas)
    assert (
        after_data["summary"]
        == "TUNE: status=attention epics_analyzed=5 drift_hotspots=0 recommendations=2"
    )

    # Also verify direct API parity
    rc, api_data = tune_lifecycle.run_tune(repo, max_epics=5)
    assert rc == 0
    assert api_data["status"] == "attention"
    assert api_data["review_telemetry"]["unbacked_oppose_rate"] == pytest.approx(0.4)


def test_lfwh_ar_03_tune_operates_strictly_read_only_without_permission_error(
    tmp_path: Path,
) -> None:
    """[LFWH-AR-03] [Tier C - Integration] d3nexus tune operates strictly read-only on repositories and never writes files or acquires exclusive state locks."""
    import tune_lifecycle

    repo = _init_repo(tmp_path / "ro_repo")
    _commit_files(
        repo,
        "[RO_ONE] First edit",
        {
            "scripts/hot_engine.py": "def run() -> int:\n    return 1\n",
            ".agents/config/charter.json": json.dumps(
                {
                    "schema_version": 1,
                    "tier": "oss",
                    "load_bearing_paths": ["scripts/hot_engine.py"],
                    "behaviour_doc_paths": ["skills/**/*.md"],
                }
            )
            + "\n",
            ".devtool/PROJECT_LEDGER.md": (
                "# Ledger\n- **[2026-12-15] `ro_one`**: Shipped ro_one\n"
            ),
            ".devtool/epic/ro_one/review_results.md": _render_round(
                number=1, position="approve"
            ),
            ".devtool/epic/ro_one/task_01.md": '---\nreview_tier: "full"\n---\n',
            ".devtool/epic/ro_one/review_audit_notes.jsonl": (
                json.dumps({"kind": "NON_BLOCKING_OBSERVATION", "text": "nit"}) + "\n"
            ),
        },
    )

    saved_modes = _set_tree_readonly(
        repo, [repo / ".devtool", repo / ".agents", repo / "scripts"]
    )
    try:
        rc, report = tune_lifecycle.run_tune(repo, max_epics=5)
        assert rc == 0
        assert report["epics_analyzed"] == 1
        assert report["status"] == "ok"

        proc = _run_cli("--repo", str(repo), "--epics", "5")
        assert proc.returncode == 0, proc.stderr
        assert "PermissionError" not in proc.stderr
        assert (
            proc.stdout.strip().splitlines()[-1]
            == "TUNE: status=ok epics_analyzed=1 drift_hotspots=0 recommendations=0"
        )
    finally:
        _restore_modes(saved_modes)


def test_merge_fallback_excludes_slot_merges_and_diffs_merge_first_parent(
    tmp_path: Path,
) -> None:
    """When PROJECT_LEDGER.md is absent, fall back strictly to `Merge epic/` merges and diff `<m>^1 <m>`."""
    import tune_lifecycle

    repo = _init_repo(tmp_path / "merge_repo")

    for idx in range(1, 4):
        branch = f"epic/merge_ep_{idx}"
        _git(repo, "checkout", "-b", branch)
        _commit_files(
            repo,
            f"Work on shared engine {idx}",
            {"scripts/hot_engine.py": f"def run() -> int:\n    return {idx}\n"},
        )
        _git(repo, "checkout", "main")
        _git(repo, "merge", "--no-ff", branch, "-m", f"Merge epic/merge_ep_{idx}")

    # Add worker-pool slot merge commits that MUST be excluded from epic discovery
    for slot in range(1, 4):
        slot_branch = f"slot_tmp_{slot}"
        _git(repo, "checkout", "-b", slot_branch)
        _commit_files(
            repo,
            f"Slot {slot} scratch edit",
            {"scripts/slot_only.py": f"SLOT = {slot}\n"},
        )
        _git(repo, "checkout", "main")
        _git(
            repo, "merge", "--no-ff", slot_branch, "-m", f"Merge slot {slot} into base"
        )

    rc, report = tune_lifecycle.run_tune(repo, max_epics=10, drift_threshold=3)
    assert rc == 0
    assert report["epics_analyzed"] == 3
    assert [h["path"] for h in report["drift_hotspots"]] == ["scripts/hot_engine.py"]
    assert report["drift_hotspots"][0]["epics_touched"] == 3
    assert report["status"] == "attention"


def test_charter_behaviour_docs_readme_suppression_principal_review_and_resilience(
    tmp_path: Path,
) -> None:
    """Behaviour docs participate in drift when declared, README.md suppresses drift, principal_review is parsed, and corrupt charter/JSONL never crashes."""
    import tune_lifecycle

    repo = _init_repo(tmp_path / "charter_repo")
    _commit_files(
        repo,
        "[INIT] Add charter",
        {
            ".agents/config/charter.json": json.dumps(
                {
                    "schema_version": 1,
                    "tier": "oss",
                    "load_bearing_paths": ["skills/**/*.md"],
                    "behaviour_doc_paths": ["skills/**/*.md"],
                }
            )
            + "\n",
        },
    )

    ledger = [
        "# Ledger",
        "- **[2026-12-10] `ep_a`**: A",
        "- **[2026-12-11] `ep_b`**: B",
        "- **[2026-12-12] `ep_c`**: C",
    ]
    _commit_files(
        repo,
        "[EP_A] Edit skill and readme-tracked mod",
        {
            "skills/demo/SKILL.md": "# Skill v1\n",
            "scripts/readme_tracked.py": "X = 1\n",
            "docs/only_vi.vi.md": "# Vietnamese mirror must not count\n",
        },
    )
    _commit_files(
        repo,
        "[EP_B] Edit skill and readme-tracked mod again",
        {
            "skills/demo/SKILL.md": "# Skill v2\n",
            "scripts/readme_tracked.py": "X = 2\n",
        },
    )
    _commit_files(
        repo,
        "[EP_C] Edit skill without docs",
        {
            "skills/demo/SKILL.md": "# Skill v3\n",
        },
    )
    # Update README.md alongside readme_tracked in a 4th epic to verify README suppression
    ledger.append("- **[2026-12-13] `ep_d`**: D")
    _commit_files(
        repo,
        "[EP_D] Edit readme_tracked with README.md update",
        {
            "scripts/readme_tracked.py": "X = 3\n",
            "README.md": "# Demo Repo\nUpdated readme_tracked docs.\n",
        },
    )

    principal_md = (
        "```markdown\n## Round 99\n- **Position**: oppose\n```\n\n"
        + _render_round(number=1, position="concerns")
        + "\n"
        + _render_round(number=2, position="approve", status="failed")
        + "\n"
        + _render_round(number=2, position="approve")
    )
    _commit_files(
        repo,
        "[LEDGER] Record ledger, principal review, and mixed audit JSONL",
        {
            ".devtool/PROJECT_LEDGER.md": "\n".join(ledger) + "\n",
            ".devtool/epic/ep_a/principal_review.md": principal_md,
            ".devtool/epic/ep_a/review_audit_notes.jsonl": (
                "not-valid-json\n"
                + json.dumps({"note": ["[NON_BLOCKING_OBSERVATION] detail"]})
                + "\n"
                + json.dumps({"non_blocking_observation": False, "kind": "BLOCKING"})
                + "\n"
            ),
        },
    )

    rc, report = tune_lifecycle.run_tune(repo, max_epics=4, drift_threshold=3)
    assert rc == 0
    assert [h["path"] for h in report["drift_hotspots"]] == ["skills/demo/SKILL.md"]
    assert report["review_telemetry"]["principal_epics_sampled"] == 1
    assert report["review_telemetry"]["avg_principal_rounds"] == 2.0
    assert report["task_reviewer"]["non_blocking_observations"] == 1

    # Corrupt charter falls back cleanly without crashing
    _commit_files(
        repo,
        "[CHORE] Corrupt charter",
        {".agents/config/charter.json": "{not valid json"},
    )
    rc2, report2 = tune_lifecycle.run_tune(repo, max_epics=4, drift_threshold=3)
    assert rc2 == 0
    assert report2["drift_hotspots"] == []


def test_cli_argument_validation_exits_two(tmp_path: Path) -> None:
    """Invalid CLI flags (`--epics < 1`, `--drift-threshold < 1`, missing/non-dir `--repo`) exit 2."""
    import tune_lifecycle

    missing = tmp_path / "does_not_exist"
    regular_file = tmp_path / "plain.txt"
    regular_file.write_text("hi\n", encoding="utf-8")

    assert tune_lifecycle.main(["--repo", str(missing)]) == 2
    assert tune_lifecycle.main(["--repo", str(regular_file)]) == 2
    assert tune_lifecycle.main(["--repo", str(tmp_path), "--epics", "0"]) == 2
    assert tune_lifecycle.main(["--repo", str(tmp_path), "--drift-threshold", "0"]) == 2

    rc, _ = tune_lifecycle.run_tune(missing)
    assert rc == 2
    rc, _ = tune_lifecycle.run_tune(tmp_path, max_epics=0)
    assert rc == 2
    rc, _ = tune_lifecycle.run_tune(tmp_path, drift_threshold=0)
    assert rc == 2

    proc = _run_cli("--repo", str(tmp_path), "--epics", "0")
    assert proc.returncode == 2


def test_in_process_main_formatting_and_edge_branches(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Exercise in-process `main()` text/JSON rendering and parser edge branches."""
    import tune_lifecycle

    # Empty repo -> text mode prints "- None" for hotspots and recommendations
    empty_repo = _init_repo(tmp_path / "empty_text", initial_commit=False)
    assert tune_lifecycle.main(["--repo", str(empty_repo)]) == 0
    empty_out = capsys.readouterr().out
    assert "- None" in empty_out
    assert (
        empty_out.strip().splitlines()[-1]
        == "TUNE: status=ok epics_analyzed=0 drift_hotspots=0 recommendations=0"
    )

    # Repo with header-only PROJECT_LEDGER.md falls back to Merge epic/ capped by max_epics
    repo = _init_repo(tmp_path / "edge_repo")
    _commit_files(
        repo,
        "[INIT] Header-only ledger",
        {".devtool/PROJECT_LEDGER.md": "# Project Ledger\n\nNo milestones yet.\n"},
    )
    for idx in range(1, 5):
        branch = f"epic/cap_ep_{idx}"
        _git(repo, "checkout", "-b", branch)
        _commit_files(
            repo,
            f"Work {idx}",
            {"scripts/hot_engine.py": f"def run() -> int:\n    return {idx}\n"},
        )
        _git(repo, "checkout", "main")
        _git(repo, "merge", "--no-ff", branch, "-m", f"Merge epic/cap_ep_{idx}.")

    # Add a slot-suffixed epic merge that must be excluded
    _git(repo, "checkout", "-b", "epic/cap_ep_9-slot-1")
    _commit_files(repo, "Slot commit", {"scripts/slot_skip.py": "X = 1\n"})
    _git(repo, "checkout", "main")
    _git(
        repo,
        "merge",
        "--no-ff",
        "epic/cap_ep_9-slot-1",
        "-m",
        "Merge epic/cap_ep_9-slot-1",
    )

    review_with_notes = (
        _render_round(number=1, position="no-objection")
        + "\n## Notes\n\n- **Position**: oppose\n"
    )
    _commit_files(
        repo,
        "[REV] Add review, principal review, and edge task files",
        {
            ".devtool/epic/cap_ep_4/review_results.md": review_with_notes,
            ".devtool/epic/cap_ep_4/principal_review.md": _render_round(
                number=1, position="approve"
            ),
            ".devtool/epic/cap_ep_4/task_01.md": "# No frontmatter task\n",
            ".devtool/epic/cap_ep_4/task_02.md": "---\nunclosed frontmatter\n",
            ".devtool/epic/cap_ep_4/review_audit_notes.jsonl": "\n",
        },
    )

    # Text mode with drift hotspots + principal_review + recommendations
    assert (
        tune_lifecycle.main(
            ["--repo", str(repo), "--epics", "3", "--drift-threshold", "3"]
        )
        == 0
    )
    text_out = capsys.readouterr().out
    assert "scripts/hot_engine.py" in text_out
    assert "principal_epics_sampled: 1" in text_out
    assert "[TIGHTEN] comprehension_drift:" in text_out
    assert (
        text_out.strip().splitlines()[-1]
        == "TUNE: status=attention epics_analyzed=3 drift_hotspots=1 recommendations=1"
    )

    # Text mode when epics_analyzed > 0 and drift_threshold > 3 -> [HOLD]
    assert (
        tune_lifecycle.main(
            ["--repo", str(repo), "--epics", "3", "--drift-threshold", "5"]
        )
        == 0
    )
    hold_out = capsys.readouterr().out
    assert "[HOLD] All monitored thresholds are within target bounds" in hold_out
    assert (
        hold_out.strip().splitlines()[-1]
        == "TUNE: status=ok epics_analyzed=3 drift_hotspots=0 recommendations=0"
    )

    # JSON mode in-process
    assert (
        tune_lifecycle.main(
            ["--repo", str(repo), "--epics", "3", "--drift-threshold", "3", "--json"]
        )
        == 0
    )
    json_data = json.loads(capsys.readouterr().out)
    assert json_data["epics_analyzed"] == 3
    assert json_data["task_reviewer"]["total_tasks"] == 2
    assert json_data["task_reviewer"]["full_review_tasks"] == 0
    assert tune_lifecycle._normalize_rel_path("./scripts/a.py") == "scripts/a.py"
    assert tune_lifecycle._is_test_path("") is False


def test_audit_observations_schema_and_hyphenated_slug_dir_fallback(
    tmp_path: Path,
) -> None:
    """Count manage_worker_pool observations lists (strings and dicts) and resolve hyphenated slugs to underscored epic dirs."""
    import tune_lifecycle

    repo = _init_repo(tmp_path / "obs_slug_repo")
    _commit_files(
        repo,
        "[ALPHA_HYPHEN] Update engine module",
        {"scripts/hot_engine.py": "def run() -> int:\n    return 10\n"},
    )
    audit_lines = [
        json.dumps(
            {
                "event": "pass1_observations",
                "task_id": "task_01",
                "slot": 1,
                "observations": [
                    "Prefer explicit path helper",
                    {"id": "OBS-1", "note": "Extract threshold constant"},
                    "Consider tightening docstring wording",
                ],
            }
        ),
        json.dumps(
            {
                "event": "pass2_observations",
                "task_id": "task_02",
                "slot": 1,
                "observations": ["Single plain-string observation"],
            }
        ),
        json.dumps(
            {
                "event": "coerced_non_blocking_approval",
                "task_id": "task_03",
                "slot": 1,
                "coerced_from_non_blocking": True,
                "observations": [],
            }
        ),
        json.dumps(
            {
                "task_id": "task_04",
                "category": "NON_BLOCKING_OBSERVATION",
                "note": "Legacy record without observations list",
            }
        ),
        json.dumps(
            {
                "event": "pass1_approved",
                "task_id": "task_05",
                "slot": 1,
                "rationale": "Clean pass with no observations",
            }
        ),
    ]
    _commit_files(
        repo,
        "[LEDGER] Record hyphenated ledger slug pointing at underscored epic dir",
        {
            ".devtool/PROJECT_LEDGER.md": (
                "# Project Ledger\n"
                "- **[2026-12-16] `alpha-hyphen`**: Shipped hyphenated slug epic\n"
            ),
            ".devtool/epic/alpha_hyphen/review_results.md": _render_round(
                number=1, position="approve"
            ),
            ".devtool/epic/alpha_hyphen/task_01.md": (
                '---\nid: "task_01"\nreview_tier: "full"\n---\n# Task 01\n'
            ),
            ".devtool/epic/alpha_hyphen/review_audit_notes.jsonl": (
                "\n".join(audit_lines) + "\n"
            ),
        },
    )

    rc, report = tune_lifecycle.run_tune(repo, max_epics=5)
    assert rc == 0
    assert report["epics_analyzed"] == 1
    assert report["analyzed_epics"] == ["alpha-hyphen"]
    assert report["review_telemetry"]["epics_sampled"] == 1
    assert report["review_telemetry"]["avg_code_rounds"] == 1.0
    assert report["task_reviewer"]["total_tasks"] == 1
    assert report["task_reviewer"]["full_review_tasks"] == 1
    # 3 (multi-item mixed list) + 1 (plain-string list) + 0 (empty list) + 1 (legacy fallback) + 0 = 5
    assert report["task_reviewer"]["non_blocking_observations"] == 5


def test_tune_emits_loosen_recommendation_when_clean_epics_overuse_full_review_tier(
    tmp_path: Path,
) -> None:
    """tune_lifecycle emits LOOSEN for task_review_tier while keeping status=ok when >=75% of >=4 tasks use full across clean 2-round epics."""
    import tune_lifecycle

    repo = _init_repo(tmp_path / "loosen_repo")
    two_round_clean = (
        _render_round(number=1, position="concerns")
        + "\n"
        + _render_round(number=2, position="approve")
    )
    ledger = ["# Project Ledger", ""]
    epics = ("clean_one", "clean_two", "clean_three")
    extra_files: dict[str, str] = {}
    for idx, slug in enumerate(epics, start=1):
        ledger.append(f"- **[2026-12-1{idx}] `{slug}`**: Shipped {slug}")
        _commit_files(
            repo,
            f"[{slug.upper()}] Add isolated module {idx}",
            {f"scripts/isolated_{idx}.py": f"VAL = {idx}\n"},
        )
        extra_files[f".devtool/epic/{slug}/review_results.md"] = two_round_clean

    # 3 full + 1 standard = 75% across 4 tasks (>= 4 and >= 0.75)
    extra_files[".devtool/epic/clean_one/task_01.md"] = (
        '---\nid: "task_01"\nreview_tier: "full"\n---\n'
    )
    extra_files[".devtool/epic/clean_one/task_02.md"] = (
        '---\nid: "task_02"\nreview_tier: "full"\n---\n'
    )
    extra_files[".devtool/epic/clean_two/task_01.md"] = (
        '---\nid: "task_01"\nreview_tier: "full"\n---\n'
    )
    extra_files[".devtool/epic/clean_three/task_01.md"] = (
        '---\nid: "task_01"\nreview_tier: "standard"\n---\n'
    )
    extra_files[".devtool/PROJECT_LEDGER.md"] = "\n".join(ledger) + "\n"
    _commit_files(repo, "[LEDGER] Record clean 2-round epics", extra_files)

    rc, report = tune_lifecycle.run_tune(repo, max_epics=5)
    assert rc == 0
    assert report["status"] == "ok"
    assert report["stance"] == "LOOSEN"
    assert report["epics_analyzed"] == 3
    assert report["drift_hotspots"] == []
    assert report["review_telemetry"]["epics_sampled"] == 3
    assert report["review_telemetry"]["avg_code_rounds"] == 2.0
    assert report["task_reviewer"]["total_tasks"] == 4
    assert report["task_reviewer"]["full_review_tasks"] == 3
    assert len(report["recommendations"]) == 1
    rec = report["recommendations"][0]
    assert rec["action"] == "LOOSEN"
    assert rec["area"] == "task_review_tier"
    assert "standard" in rec["detail"]

    text_proc = _run_cli("--repo", str(repo), "--epics", "5")
    assert text_proc.returncode == 0, text_proc.stderr
    assert "[LOOSEN] task_review_tier:" in text_proc.stdout
    assert (
        text_proc.stdout.strip().splitlines()[-1]
        == "TUNE: status=ok epics_analyzed=3 drift_hotspots=0 recommendations=1"
    )

    # Dropping full ratio below 75% (2/4 = 50%) returns to HOLD with 0 recommendations
    _commit_files(
        repo,
        "[CHORE] Lower full review ratio below threshold",
        {
            ".devtool/epic/clean_two/task_01.md": (
                '---\nid: "task_01"\nreview_tier: "standard"\n---\n'
            )
        },
    )
    rc_hold, hold_report = tune_lifecycle.run_tune(repo, max_epics=5)
    assert rc_hold == 0
    assert hold_report["status"] == "ok"
    assert hold_report["stance"] == "HOLD"
    assert hold_report["recommendations"] == []


def test_tune_reports_first_pass_verdicts_of_the_task_reviewer(tmp_path: Path) -> None:
    """The dispatch ledger of the analysed epics gives first-pass approvals and blockers; other lines do not count."""
    import tune_lifecycle

    repo = _init_repo(tmp_path / "verdict_repo")

    def line(review: Any, persona: str = "ai_architect_reviewer") -> str:
        return json.dumps({"persona": persona, "status": "ok", "review": review})

    ledger = [
        line({"verdict": "APPROVED", "pass": 1, "blockers": 0}),
        line({"verdict": "APPROVED", "pass": "1", "blockers": 0}),
        line({"verdict": "APPROVED"}),
        line({"verdict": "CHANGES_REQUESTED", "pass": 1, "blockers": 3}),
        line({"verdict": "APPROVED", "pass": 2, "blockers": 0}),
        line({"verdict": "PASS", "failures": 0}, persona="programmer"),
        json.dumps({"persona": "ai_architect_reviewer", "status": "ok"}),
        line("APPROVED"),
        "not json",
    ]
    _commit_files(
        repo,
        "[LEDGER] Record two epics",
        {
            ".devtool/PROJECT_LEDGER.md": (
                "# Project Ledger\n- **[2026-12-16] `alpha-hyphen`**: Shipped\n"
            ),
            ".devtool/epic/alpha_hyphen/review_results.md": _render_round(
                number=1, position="approve"
            ),
            ".devtool/logs/dispatch_alpha-hyphen.jsonl": "\n".join(ledger) + "\n",
            ".devtool/logs/dispatch_other_epic.jsonl": ledger[0] + "\n",
        },
    )

    rc, report = tune_lifecycle.run_tune(repo, max_epics=5)

    assert rc == 0
    signal = report["task_reviewer"]
    assert signal["first_pass_reviews"] == 4
    assert signal["first_pass_approved"] == 3
    assert signal["first_pass_blockers"] == 3
    text = _run_cli("--repo", str(repo)).stdout
    assert "- first_pass_reviews: 4 (approved=3, blockers=3)" in text


def test_tune_reports_no_verdict_line_without_records(tmp_path: Path) -> None:
    """Epics dispatched before verdicts were stored show zero reviews and no approval figure."""
    repo = _init_repo(tmp_path / "old_repo")
    text = _run_cli("--repo", str(repo)).stdout
    assert "- first_pass_reviews: 0" in text
    assert "approved=" not in text
