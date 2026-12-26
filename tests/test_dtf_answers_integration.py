"""Tier C integration tests for Task 01 of dispatch_truthfulness: a blank answer is a failure.

Covers BDD Scenarios:
- DTF-HP-01: An answer passes, with and without the JSON requirement
- DTF-EC-01: A blank answer is no_output for every CLI, and the reason names a refusal
- DTF-ST-01: A blank answer from a pool profile is neither rotated nor retried
- DTF-AR-01: One module knows the refusal text and every test has its own lock and worker folder
- DTF-FR-01: The runner's own launch path applies the same rule, and prose is refused only when JSON was required
"""

from __future__ import annotations

from collections.abc import Callable
import json
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEV_CONFIG_SCRIPT = SCRIPTS_DIR / "dev_config.py"
RUNNER_SCRIPTS_DIR = REPO_ROOT / "skills" / "dev-lifecycle" / "resources" / "scripts"
DEV_IMPL_SCRIPTS_DIR = (
    REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
)

REFUSAL_LINE = (
    'jetski: no output produced — a tool required the "read_file" permission '
    "that headless mode cannot prompt for, so it was auto-denied."
)
SUBPROCESS_TIMEOUT_SECONDS = 90


@pytest.fixture(autouse=True)
def real_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The temporary home: `REAL_HOME` and `HOME` both name it, so no test reaches the host's state."""
    home = tmp_path / "temporary_home"
    home.mkdir()
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("HOME", str(home))
    for name in (
        "AGY_PROFILE",
        "ANTIGRAVITY_PROFILE",
        "D3NEXUS_AGY_DIRECT_LOCK_HELD",
        "D3NEXUS_DISPATCH_MIN_FREE_DISK_GB",
        "D3NEXUS_IDLE_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(name, raising=False)
    return home


def _dispatch_modules() -> SimpleNamespace:
    """The modules under test, imported in the test body so a missing one fails the test and not the collection."""
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    import _dispatch_answer
    import agy_dispatch
    import agy_profile_pool
    import persona_config

    return SimpleNamespace(
        answer=_dispatch_answer,
        dispatch=agy_dispatch,
        pool=agy_profile_pool,
        pc=persona_config,
    )


def _lifecycle_runner() -> ModuleType:
    for path in (DEV_IMPL_SCRIPTS_DIR, RUNNER_SCRIPTS_DIR):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    import lifecycle_runner as runner_module

    return runner_module


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _init_git_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
    for argv in (
        ["git", "init", "-q"],
        ["git", "config", "user.email", "test@example.invalid"],
        ["git", "config", "user.name", "Test Engineer"],
    ):
        subprocess.run(argv, cwd=repo, env=env, check=True)
    (repo / "README.md").write_text("init\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=repo, env=env, check=True)
    subprocess.run(
        ["git", "commit", "-q", "-m", "initial"], cwd=repo, env=env, check=True
    )


def _write_stub_cli(bin_dir: Path, name: str, body: str) -> None:
    """An executable script named `name`; it drains stdin first, as a real CLI reads its prompt."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    stub = bin_dir / name
    stub.write_text(
        f"#!{sys.executable}\nimport sys\nsys.stdin.read()\n{body}", encoding="utf-8"
    )
    stub.chmod(0o755)


def _path_with(monkeypatch: pytest.MonkeyPatch, bin_dir: Path) -> None:
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")


def _binding(pc: ModuleType, cli: str) -> Any:
    return pc.PersonaBinding(
        persona="programmer",
        alias=f"{cli}-alias",
        cli=cli,
        model_id="sonnet" if cli == "claude" else "gemini-4-hydrogen-xhigh",
        effort="high",
        quota_pool="gemini5h" if cli == "agy" else "provider",
        fallback_alias=None,
        sources={"model": "cli", "effort": "cli"},
    )


def _make_pool(real_home: Path, profiles: tuple[str, ...]) -> None:
    for name in profiles:
        (real_home / "antigravity_homes" / name).mkdir(parents=True, exist_ok=True)
    _write_json(
        real_home / ".d3nexus" / "agy_profiles.json",
        {
            "schema_version": 1,
            "pool": [
                {"profile": name, "priority": index + 1}
                for index, name in enumerate(profiles)
            ],
            "lease_ttl_seconds": 180,
            "heartbeat_seconds": 30,
            "exhausted_recheck_seconds": 600,
            "agy_extra_args": [],
        },
    )


def _healthy_fetcher(_profile: str) -> dict[str, Any]:
    return {
        "status": "ACTIVE",
        "gemini5h": {"fraction": 0.90, "resetTime": "2026-11-17T14:00:00Z"},
        "geminiWeekly": {"fraction": 0.80, "resetTime": "2026-11-22T00:00:00Z"},
    }


def _fixed_launcher(rc: int, out: str, err: str) -> Callable[..., tuple[int, str, str]]:
    def launcher(argv: list[str], **_kwargs: Any) -> tuple[int, str, str]:
        return rc, out, err

    return launcher


def _run_dev_config_dispatch(
    project: Path, prompt: Path, log: Path, *extra: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(DEV_CONFIG_SCRIPT),
            "--project-root",
            str(project),
            "dispatch",
            "--persona",
            "programmer",
            "--prompt-file",
            str(prompt),
            "--cwd",
            str(project),
            "--log",
            str(log),
            *extra,
        ],
        env=dict(os.environ),
        capture_output=True,
        text=True,
        check=False,
        timeout=SUBPROCESS_TIMEOUT_SECONDS,
    )


def _claude_project(tmp_path: Path) -> tuple[Path, Path]:
    """A project whose personas all run on `claude`, and a prompt file for it."""
    project = tmp_path / "project"
    project.mkdir()
    _write_json(
        project / ".agents" / "config" / "personas.json",
        {"schema_version": 1, "active_preset": "all-claude"},
    )
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("do the task\n", encoding="utf-8")
    return project, prompt


def test_dtf_hp_01_an_answer_passes_with_and_without_the_json_requirement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[DTF-HP-01] An answer passes, with and without the JSON requirement."""
    project, prompt = _claude_project(tmp_path)
    cases = [
        ('print("```json\\n{\\"status\\": \\"DONE\\"}\\n```")', ("--require-json",)),
        ('print(\'{"status": "DONE"}\')', ("--require-json",)),
        ('print("All checks passed.")', ()),
    ]
    for index, (body, flags) in enumerate(cases):
        bin_dir = tmp_path / f"bin_{index}"
        _write_stub_cli(bin_dir, "claude", body + "\n")
        _path_with(monkeypatch, bin_dir)
        proc = _run_dev_config_dispatch(
            project, prompt, tmp_path / f"case_{index}.log", *flags
        )
        assert proc.returncode == 0, (index, proc.stdout, proc.stderr)
        result = json.loads(proc.stdout)
        assert result["status"] == "ok", (index, result)
        assert result["exit_code"] == 0
        assert result["reason"] is None


def _blank_answer_cases() -> list[tuple[str, str, str, str, str | None]]:
    """`(label, stdout, stderr, expected status, expected reason)` for the four outputs of DTF-EC-01."""
    return [
        ("blank with detail", " \n\t\n", "boom detail", "no_output", "empty_reply"),
        ("refusal on stderr", "", REFUSAL_LINE, "no_output", "permission_denied"),
        ("refusal on stdout", REFUSAL_LINE, "", "no_output", "permission_denied"),
        ("answer and refusal", "Done.", REFUSAL_LINE, "ok", None),
    ]


def test_dtf_ec_01_blank_answer_is_no_output_for_every_cli(
    tmp_path: Path, real_home: Path
) -> None:
    """[DTF-EC-01] A blank answer is no_output for every CLI, and the reason names a refusal."""
    mods = _dispatch_modules()
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("work\n", encoding="utf-8")
    pooled_options: dict[str, Any] = {
        "fetcher": _healthy_fetcher,
        "resident_probe": lambda _p: False,
        "preflight": lambda: 0,
    }

    def run(binding: Any, out: str, err: str, label: str, **options: Any) -> Any:
        return mods.dispatch.run_on_pool(
            binding,
            "write",
            prompt_file=prompt,
            cwd=repo,
            log=tmp_path / f"{label}.log",
            owner={
                "repo": "repo",
                "epic": "",
                "task": "t1",
                "slot": 1,
                "role": "runner",
            },
            real_home=real_home,
            host_profile="host_x",
            launcher=_fixed_launcher(0, out, err),
            **options,
        )

    def check(res: Any, where: str, status: str, reason: str | None) -> None:
        assert res.status == status, (where, res)
        assert res.exit_code == (0 if status == "ok" else 1), (where, res)
        assert res.reason == reason, (where, res)
        assert res.attempts == 1, (where, res)

    # An empty pool: claude, codex, kiro and agy all run direct.
    _write_json(
        real_home / ".d3nexus" / "agy_profiles.json", {"schema_version": 1, "pool": []}
    )
    for cli in ("claude", "codex", "kiro", "agy"):
        for index, (label, out, err, status, reason) in enumerate(
            _blank_answer_cases()
        ):
            res = run(_binding(mods.pc, cli), out, err, f"{cli}_{index}")
            check(res, f"{cli}: {label}", status, reason)
    # A pool of one profile: the leased path judges the answer the same way.
    _make_pool(real_home, ("prof_a",))
    for index, (label, out, err, status, reason) in enumerate(_blank_answer_cases()):
        res = run(
            _binding(mods.pc, "agy"), out, err, f"pooled_{index}", **pooled_options
        )
        check(res, f"pooled agy: {label}", status, reason)
        assert res.profile_used == "prof_a"

    # The report quotes the stderr tail, or the refusal line wherever it was printed.
    for cli, options in (("claude", {}), ("agy", pooled_options)):
        blank = run(
            _binding(mods.pc, cli), " \n\t\n", "boom detail", f"report_{cli}", **options
        )
        assert "boom detail" in "\n".join(blank.report)
        for out, err in (("", REFUSAL_LINE), (REFUSAL_LINE, "")):
            refused = run(_binding(mods.pc, cli), out, err, f"refused_{cli}", **options)
            assert "jetski: no output produced" in "\n".join(refused.report)


def test_dtf_st_01_blank_pool_answer_is_neither_rotated_nor_retried(
    tmp_path: Path, real_home: Path
) -> None:
    """[DTF-ST-01] A blank answer from a pool profile is neither rotated nor retried."""
    mods = _dispatch_modules()
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("work\n", encoding="utf-8")
    _make_pool(real_home, ("prof_a", "prof_b"))
    calls: list[str | None] = []

    def counting_launcher(
        argv: list[str], *, profile: str | None = None, **_kw: Any
    ) -> tuple[int, str, str]:
        calls.append(profile)
        return 0, "", ""

    res = mods.dispatch.run_on_pool(
        mods.pc.resolve_persona("programmer", repo, real_home=real_home),
        "write",
        prompt_file=prompt,
        cwd=repo,
        log=tmp_path / "blank.log",
        owner={
            "repo": "repo",
            "epic": "demo_epic",
            "task": "t1",
            "slot": 1,
            "role": "runner",
        },
        real_home=real_home,
        host_profile="host_x",
        launcher=counting_launcher,
        fetcher=_healthy_fetcher,
        resident_probe=lambda _p: False,
        preflight=lambda: 0,
    )

    assert len(calls) == 1
    assert res.attempts == 1
    assert res.status == "no_output"
    status = mods.pool.pool_status(real_home=real_home)
    assert all(entry["leased_by"] == [] for entry in status["profiles"])
    ledger = repo / ".devtool" / "logs" / "dispatch_demo_epic.jsonl"
    last = json.loads(ledger.read_text(encoding="utf-8").splitlines()[-1])
    assert last["status"] == "no_output"
    assert last["exit_code"] == 1


def test_dtf_ar_01_one_module_knows_the_refusal_text_and_tests_have_own_folders(
    tmp_path: Path,
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """[DTF-AR-01] One module knows the refusal text and every test has its own lock and worker folder."""
    listing = subprocess.run(
        [
            "git",
            "ls-files",
            "--cached",
            "--others",
            "--exclude-standard",
            "--",
            "scripts",
            "skills",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    sources = [
        path
        for path in listing
        if path.endswith(".py")
        and not Path(path).name.startswith("test_")
        and (REPO_ROOT / path).is_file()
    ]
    holders = [
        path
        for path in sources
        if "no output produced"
        in (REPO_ROOT / path).read_text(encoding="utf-8", errors="replace")
    ]
    assert holders == ["scripts/_dispatch_answer.py"]

    lifecycle_runner = _lifecycle_runner()
    runner = lifecycle_runner.LifecycleRunner(
        tmp_path, "demo", lifecycle_runner.RunnerConfig(base_branch="main")
    )
    runner.config.resolve_binding = lambda persona, root=None: SimpleNamespace(  # type: ignore[method-assign]
        cli="agy", model_id="gemini-4-carbon-high", effort="high"
    )
    prompt = runner._build_task_reviewer_prompt(
        "task_01_demo", None, tmp_path, "abc1234", review_pass=1
    )
    assert _dispatch_modules().answer.AGY_READ_ONLY_RULE in prompt

    base = tmp_path_factory.getbasetemp().resolve()
    lock_dir = Path(os.environ["D3NEXUS_LOCK_DIR"]).resolve()
    worker_dir = Path(os.environ["D3NEXUS_WORKER_DIR"]).resolve()
    assert base in lock_dir.parents
    assert base in worker_dir.parents
    assert lock_dir != worker_dir


def test_dtf_fr_01_runner_launch_path_applies_the_rule_and_prose_needs_json_to_fail(
    tmp_path: Path,
    real_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[DTF-FR-01] The runner's own launch path applies the same rule, and prose is refused only when JSON was required."""
    project, prompt = _claude_project(tmp_path)
    blank_bin = tmp_path / "bin_blank"
    _write_stub_cli(blank_bin, "claude", 'sys.stderr.write("boom detail\\n")\n')
    _path_with(monkeypatch, blank_bin)
    dispatcher = _lifecycle_runner().ModelDispatcher(
        project, timeout_seconds=60, real_home=real_home
    )

    rc, _out, err = dispatcher.dispatch("claude", [], "brief")

    assert rc == 1
    assert err.startswith("no_output: empty_reply")
    assert "boom detail" in err

    prose_bin = tmp_path / "bin_prose"
    _write_stub_cli(prose_bin, "claude", 'print("Waiting for the test run.")\n')
    _path_with(monkeypatch, prose_bin)
    strict = _run_dev_config_dispatch(
        project, prompt, tmp_path / "strict.log", "--require-json"
    )
    assert strict.returncode == 1, (strict.stdout, strict.stderr)
    strict_result = json.loads(strict.stdout)
    assert strict_result["status"] == "no_summary"
    assert strict_result["reason"] == "no_json_object"
    relaxed = _run_dev_config_dispatch(project, prompt, tmp_path / "relaxed.log")
    assert relaxed.returncode == 0, (relaxed.stdout, relaxed.stderr)
    assert json.loads(relaxed.stdout)["status"] == "ok"


def _json_answer(data: Any) -> str:
    return f"Review done.\n```json\n{json.dumps(data, indent=2)}\n```\n"


def test_the_dispatch_ledger_keeps_the_verdict_of_a_review(
    tmp_path: Path, real_home: Path
) -> None:
    """A review leaves its verdict and finding counts in the ledger; an answer without a verdict leaves none."""
    mods = _dispatch_modules()
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("review\n", encoding="utf-8")
    rejected = {
        "task_id": "t1",
        "pass": 1,
        "verdict": "CHANGES_REQUESTED",
        "head_sha": "abc123",
        "done_gate": "FAIL",
        "blockers": [{"file": "a.py"}, {"file": "b.py"}],
        "observations": ["rename x"],
    }
    quoted_then_final = _json_answer({"verdict": "FAIL", "blockers": []})
    cases: list[tuple[str, dict[str, Any] | None]] = [
        (
            _json_answer(rejected),
            {
                "verdict": "CHANGES_REQUESTED",
                "pass": 1,
                "done_gate": "FAIL",
                "head_sha": "abc123",
                "blockers": 2,
                "observations": 1,
            },
        ),
        # The last block is the answer; an earlier one may be a quotation.
        (
            quoted_then_final + _json_answer({"verdict": "PASS", "failures": []}),
            {"verdict": "PASS", "failures": 0},
        ),
        # The whole answer is the object, and a field of an unexpected type is left out.
        (
            json.dumps({"verdict": "APPROVED", "blockers": "none", "pass": None}),
            {"verdict": "APPROVED"},
        ),
        (_json_answer({"status": "DONE"}), None),
        (_json_answer({"verdict": ["APPROVED"]}), None),
        ("All checks passed.", None),
    ]
    _make_pool(real_home, ("prof_a",))
    pooled = {
        "fetcher": _healthy_fetcher,
        "resident_probe": lambda _p: False,
        "preflight": lambda: 0,
    }
    ledger = repo / ".devtool" / "logs" / "dispatch_epic_a.jsonl"
    runs: tuple[tuple[str, dict[str, Any]], ...] = (("claude", {}), ("agy", pooled))
    for cli, options in runs:
        for index, (out, expected) in enumerate(cases):
            result = mods.dispatch.run_on_pool(
                _binding(mods.pc, cli),
                "read-only",
                prompt_file=prompt,
                cwd=repo,
                log=tmp_path / f"{cli}_{index}.log",
                owner={"repo": "repo", "epic": "epic_a", "task": "t1", "slot": 1},
                real_home=real_home,
                host_profile="host_x",
                launcher=_fixed_launcher(0, out, ""),
                **options,
            )
            record = json.loads(ledger.read_text(encoding="utf-8").splitlines()[-1])
            assert result.status == record["status"] == "ok", (cli, index, result)
            assert result.review == expected, (cli, index)
            assert record.get("review") == expected, (cli, index)
            assert ("review" in record) is (expected is not None), (cli, index)
