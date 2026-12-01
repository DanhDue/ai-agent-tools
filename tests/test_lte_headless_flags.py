"""Tier C integration tests for Task 04: lean headless sessions.

Covers BDD scenarios:
- LTE-HP-06: Configured headless flags are appended to the Claude command
- LTE-HP-07: The session-start hook is silent for a headless dispatch
- LTE-EC-05: An empty flag list reproduces the previous Claude command exactly
- LTE-EC-06: Headless flags are never added to another CLI
- LTE-EC-11: The headless measurement selects the cheapest eligible flag set
- LTE-AR-03: The session-start hook is unchanged for interactive sessions
- LTE-FR-07: A flag set the CLI rejects is recorded and never selected
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
HOOK = REPO_ROOT / "hooks" / "session-start"
MEASURE_SCRIPT = SCRIPTS_DIR / "measure_headless_baseline.py"
RESUME_SCRIPT = SCRIPTS_DIR / "resume_context.py"
DEV_CONFIG_SCRIPT = SCRIPTS_DIR / "dev_config.py"
DEFAULT_CONFIG = SCRIPTS_DIR / "personas.default.json"

SHIPPED_FLAGS = [
    "--strict-mcp-config",
    "--tools",
    "Bash,Read,Edit,Write,Glob,Grep,Skill",
]
CANDIDATE_ORDER = [
    "baseline",
    "mcp_off",
    "tools",
    "mcp_off_tools",
    "no_slash_commands",
    "bare",
]
POISON_FLAGS = ["--poison-from-host-config"]


def _load(private_name: str, filename: str) -> ModuleType:
    """Load a production module by path under a private name so patches cannot leak."""
    existing = sys.modules.get(private_name)
    if existing is not None:
        return existing
    path = SCRIPTS_DIR / filename
    if not path.is_file():
        pytest.fail(f"Expected module does not exist yet: {path}")
    spec = importlib.util.spec_from_file_location(private_name, str(path))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[private_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(private_name, None)
        raise
    return module


def _persona_mod() -> ModuleType:
    return _load("_lte_hf_persona_config", "persona_config.py")


def _dispatch_mod() -> ModuleType:
    return _load("_lte_hf_agy_dispatch", "agy_dispatch.py")


def _measure_mod() -> ModuleType:
    return _load("_lte_hf_measure_headless_baseline", "measure_headless_baseline.py")


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _binding(cli: str, *, model: str = "m", effort: str = "high") -> Any:
    return _persona_mod().PersonaBinding(
        persona="programmer",
        alias=f"{cli}-alias",
        cli=cli,
        model_id=model,
        effort=effort,
        quota_pool=cli,
        fallback_alias=None,
        sources={},
    )


def _git_env() -> dict[str, str]:
    return {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null"}


def _init_repo(repo: Path) -> Path:
    repo.mkdir(parents=True, exist_ok=True)
    for args in (
        ["init", "-q", "-b", "main"],
        ["config", "user.name", "Test User"],
        ["config", "user.email", "test@example.com"],
    ):
        subprocess.run(
            ["git", *args], cwd=repo, env=_git_env(), capture_output=True, check=True
        )
    (repo / "README.md").write_text("# Test Repo\n", encoding="utf-8")
    subprocess.run(
        ["git", "add", "README.md"],
        cwd=repo,
        env=_git_env(),
        capture_output=True,
        check=True,
    )
    subprocess.run(
        ["git", "commit", "-q", "-m", "Initial commit"],
        cwd=repo,
        env=_git_env(),
        capture_output=True,
        check=True,
    )
    return repo


def _stub_cli(tmp_path: Path, plan: dict[str, Any]) -> tuple[Path, Path]:
    """Create an executable stub CLI answering per candidate flag set; return (cli, call log)."""
    plan_path = tmp_path / "stub_plan.json"
    log_path = tmp_path / "stub_calls.jsonl"
    _write_json(plan_path, plan)
    stub = tmp_path / "stub_cli.py"
    stub.write_text(
        f"""#!{sys.executable}
import json
import os
import sys
import time

PLAN = json.load(open({str(plan_path)!r}, encoding="utf-8"))
TOOLS = "Bash,Read,Edit,Write,Glob,Grep,Skill"
NAMES = {{
    "": "baseline",
    "--strict-mcp-config": "mcp_off",
    f"--tools {{TOOLS}}": "tools",
    f"--strict-mcp-config --tools {{TOOLS}}": "mcp_off_tools",
    "--disable-slash-commands": "no_slash_commands",
    "--bare": "bare",
}}
args = sys.argv[1:]
prompt = sys.stdin.read()
with open({str(log_path)!r}, "a", encoding="utf-8") as log:
    log.write(json.dumps({{"argv": args, "stdin": prompt, "cwd": os.getcwd()}}) + "\\n")
flags = " ".join(args[args.index("--output-format") + 2 :])
spec = PLAN.get(NAMES.get(flags, "unknown"), {{"exit": 64}})
if isinstance(spec, int):
    context = spec
    usage = {{
        "input_tokens": 10,
        "cache_read_input_tokens": context - 110,
        "cache_creation_input_tokens": 100,
    }}
    print(json.dumps({{"is_error": False, "result": "OK", "usage": usage}}))
    sys.exit(0)
if "sleep" in spec:
    time.sleep(spec["sleep"])
if "stdout" in spec:
    print(spec["stdout"])
sys.stderr.write(spec.get("stderr", ""))
sys.exit(spec.get("exit", 0))
""",
        encoding="utf-8",
    )
    stub.chmod(0o755)
    return stub, log_path


def _run_measure(
    tmp_path: Path, plan: dict[str, Any], *extra: str
) -> tuple[subprocess.CompletedProcess[str], dict[str, Any], Path]:
    stub, log_path = _stub_cli(tmp_path, plan)
    out = tmp_path / "out" / "baseline.json"
    proc = subprocess.run(
        [
            sys.executable,
            str(MEASURE_SCRIPT),
            "--cli",
            str(stub),
            "--out",
            str(out),
            *extra,
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    report = json.loads(out.read_text(encoding="utf-8")) if out.is_file() else {}
    return proc, report, log_path


def _by_name(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {c["name"]: c for c in report["candidates"]}


def _hook_env(**overrides: str | None) -> dict[str, str]:
    env = dict(os.environ)
    for key in ("D3NEXUS_HEADLESS", "CLAUDE_PLUGIN_ROOT", "D3NEXUS_OBS_DIR"):
        env.pop(key, None)
    for key, value in overrides.items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    return env


def _run_hook(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(HOOK)],
        input="",
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def _capture_launcher(calls: list[dict[str, Any]]) -> Any:
    def launcher(
        argv: list[str],
        *,
        cwd: Path,
        env: dict[str, str],
        stdin_text: str,
        profile: str | None,
        via_ag_run: bool,
    ) -> tuple[int, str, str]:
        _ = (profile, via_ag_run)
        calls.append({"argv": list(argv), "cwd": cwd, "env": env, "stdin": stdin_text})
        return (0, "ok\n", "")

    return launcher


class TestLteHeadlessFlags_Integration:
    @pytest.fixture(autouse=True)
    def _isolated_host(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Poison the host persona config so any read of it shows up in an argv."""
        host_home = tmp_path / "host_home"
        _write_json(
            host_home / ".d3nexus" / "personas.json",
            {"schema_version": 1, "headless_flags": {"claude": POISON_FLAGS}},
        )
        monkeypatch.setenv("HOME", str(host_home))
        monkeypatch.setenv("REAL_HOME", str(host_home))
        monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
        monkeypatch.delenv("AGY_PROFILE", raising=False)
        monkeypatch.delenv("ANTIGRAVITY_PROFILE", raising=False)
        monkeypatch.delenv("D3NEXUS_HEADLESS", raising=False)

    # ------------------------------------------------------------------ builder

    def test_lte_hp_06_configured_flags_are_appended_for_claude(self) -> None:
        """[LTE-HP-06] Configured headless flags follow the permission flags of the Claude command."""
        pc = _persona_mod()
        binding = _binding("claude", model="m", effort="high")
        flags = ["--strict-mcp-config", "--tools", "Bash,Read"]

        write_argv = pc.build_dispatch_argv(binding, "write", headless_flags=flags)
        read_argv = pc.build_dispatch_argv(binding, "read-only", headless_flags=flags)

        assert write_argv == [
            "claude",
            "-p",
            "--model",
            "m",
            "--effort",
            "high",
            "--dangerously-skip-permissions",
            "--strict-mcp-config",
            "--tools",
            "Bash,Read",
        ]
        assert read_argv == [
            "claude",
            "-p",
            "--model",
            "m",
            "--effort",
            "high",
            "--permission-mode",
            "plan",
            "--strict-mcp-config",
            "--tools",
            "Bash,Read",
        ]

    def test_lte_hp_06_flags_are_copied_not_aliased(self) -> None:
        """[LTE-HP-06] The returned argv owns its list, so a caller's flag list stays untouched."""
        pc = _persona_mod()
        flags = ["--strict-mcp-config"]
        argv = pc.build_dispatch_argv(_binding("claude"), "write", headless_flags=flags)
        argv.append("--mutated")
        assert flags == ["--strict-mcp-config"]

    def test_lte_ec_05_empty_flag_list_reproduces_the_previous_claude_command(
        self,
    ) -> None:
        """[LTE-EC-05] An empty or absent flag list yields the previous Claude argv exactly."""
        pc = _persona_mod()
        binding = _binding("claude", model="m", effort="none")

        assert pc.build_dispatch_argv(binding, "write") == [
            "claude",
            "-p",
            "--model",
            "m",
            "--dangerously-skip-permissions",
        ]
        assert pc.build_dispatch_argv(binding, "read-only", headless_flags=[]) == [
            "claude",
            "-p",
            "--model",
            "m",
            "--permission-mode",
            "plan",
        ]
        assert pc.build_dispatch_argv(
            binding, "write", headless_flags=None
        ) == pc.build_dispatch_argv(binding, "write")

    @pytest.mark.parametrize("cli", ["agy", "codex", "kiro"])
    def test_lte_ec_06_flags_are_never_added_to_another_cli(self, cli: str) -> None:
        """[LTE-EC-06] build_dispatch_argv ignores headless flags for agy, codex and kiro."""
        pc = _persona_mod()
        binding = _binding(cli)
        for mode in ("write", "read-only"):
            plain = pc.build_dispatch_argv(binding, mode)
            flagged = pc.build_dispatch_argv(
                binding, mode, headless_flags=["--strict-mcp-config"]
            )
            assert flagged == plain
            assert "--strict-mcp-config" not in flagged

    # ------------------------------------------------------------ configuration

    def test_lte_hp_06_shipped_default_is_the_mcp_off_tools_candidate(self) -> None:
        """[LTE-HP-06] personas.default.json ships headless_flags.claude equal to the mcp_off_tools flags."""
        shipped = json.loads(DEFAULT_CONFIG.read_text(encoding="utf-8"))
        assert shipped["headless_flags"] == {"claude": SHIPPED_FLAGS}

        pc = _persona_mod()
        measure = _measure_mod()
        by_name = {name: list(flags) for name, flags, _ in measure.CANDIDATES}
        assert by_name["mcp_off_tools"] == SHIPPED_FLAGS
        assert (
            pc.resolve_headless_flags(
                "claude", REPO_ROOT, real_home=Path("/nonexistent")
            )
            == SHIPPED_FLAGS
        )

    def test_lte_hp_06_layers_replace_the_whole_list_for_one_cli(
        self, tmp_path: Path
    ) -> None:
        """[LTE-HP-06] A higher layer replaces the claude list as a whole; other CLIs keep lower layers."""
        pc = _persona_mod()
        project = tmp_path / "project"
        real_home = tmp_path / "real_home"
        project.mkdir()

        assert pc.resolve_headless_flags("claude", project, real_home) == SHIPPED_FLAGS

        _write_json(
            real_home / ".d3nexus" / "personas.json",
            {
                "schema_version": 1,
                "headless_flags": {
                    "claude": ["--strict-mcp-config"],
                    "codex": ["--from-global"],
                },
            },
        )
        assert pc.resolve_headless_flags("claude", project, real_home) == [
            "--strict-mcp-config"
        ]
        assert pc.resolve_headless_flags("codex", project, real_home) == [
            "--from-global"
        ]

        _write_json(
            project / ".agents" / "config" / "personas.json",
            {"schema_version": 1, "headless_flags": {"claude": []}},
        )
        assert pc.resolve_headless_flags("claude", project, real_home) == []
        assert pc.resolve_headless_flags("codex", project, real_home) == [
            "--from-global"
        ]
        assert pc.resolve_headless_flags("kiro", project, real_home) == []

    @pytest.mark.parametrize(
        "bad",
        [
            ["--strict-mcp-config"],
            "--strict-mcp-config",
            {"claude": "--strict-mcp-config"},
            {"claude": None},
            {"claude": ["--ok", 3]},
        ],
        ids=["list", "string", "string-value", "null-value", "non-string-item"],
    )
    def test_lte_hp_06_malformed_headless_flags_are_rejected(
        self, tmp_path: Path, bad: Any
    ) -> None:
        """[LTE-HP-06] headless_flags must map a CLI name to a list of strings, in every layer."""
        pc = _persona_mod()
        project = tmp_path / "project"
        real_home = tmp_path / "real_home"
        project.mkdir()
        _write_json(
            real_home / ".d3nexus" / "personas.json",
            {"schema_version": 1, "headless_flags": bad},
        )
        with pytest.raises(pc.PersonaConfigError, match="headless_flags"):
            pc.resolve_headless_flags("claude", project, real_home)

        (real_home / ".d3nexus" / "personas.json").unlink()
        merged = pc.load_persona_config(project, real_home=real_home)
        merged["headless_flags"] = bad
        with pytest.raises(pc.PersonaConfigError, match="headless_flags"):
            pc.validate_merged_config(merged)

    # ---------------------------------------------------------------- dispatch

    def test_lte_hp_06_direct_dispatch_runs_the_resolved_argv(
        self, tmp_path: Path
    ) -> None:
        """[LTE-HP-06] A direct Claude dispatch runs the configured flags and sets D3NEXUS_HEADLESS=1."""
        dispatch = _dispatch_mod()
        pc = _persona_mod()
        repo = _init_repo(tmp_path / "repo")
        sub = repo / "pkg" / "inner"
        sub.mkdir(parents=True)
        real_home = tmp_path / "real_home"
        _write_json(
            real_home / ".d3nexus" / "personas.json",
            {"schema_version": 1, "headless_flags": {"claude": ["--from-global"]}},
        )
        _write_json(
            repo / ".agents" / "config" / "personas.json",
            {"schema_version": 1, "headless_flags": {"claude": ["--from-project"]}},
        )
        prompt = tmp_path / "prompt.txt"
        prompt.write_text("do the work\n", encoding="utf-8")
        binding = _binding("claude", model="m", effort="high")

        calls: list[dict[str, Any]] = []
        for mode in ("write", "read-only"):
            result = dispatch.run_on_pool(
                binding,
                mode,
                prompt_file=prompt,
                cwd=sub,
                log=tmp_path / f"{mode}.log",
                owner="lte-test",
                real_home=real_home,
                launcher=_capture_launcher(calls),
            )
            assert result.status == "ok"

        assert calls[0]["argv"] == pc.build_dispatch_argv(
            binding, "write", headless_flags=["--from-project"]
        )
        assert calls[1]["argv"] == pc.build_dispatch_argv(
            binding, "read-only", headless_flags=["--from-project"]
        )
        assert calls[0]["argv"][-1] == "--from-project"
        assert POISON_FLAGS[0] not in calls[0]["argv"]
        assert calls[0]["stdin"] == "do the work\n"
        assert all(c["env"]["D3NEXUS_HEADLESS"] == "1" for c in calls)

    def test_lte_hp_06_direct_dispatch_falls_back_to_cwd_outside_git(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[LTE-HP-06] Without a git top level the working directory is the project root."""
        dispatch = _dispatch_mod()
        plain = tmp_path / "plain"
        plain.mkdir()
        monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
        real_home = tmp_path / "real_home"
        real_home.mkdir()
        _write_json(
            plain / ".agents" / "config" / "personas.json",
            {"schema_version": 1, "headless_flags": {"claude": ["--from-cwd"]}},
        )
        prompt = tmp_path / "prompt.txt"
        prompt.write_text("x\n", encoding="utf-8")

        calls: list[dict[str, Any]] = []
        dispatch.run_on_pool(
            _binding("claude"),
            "write",
            prompt_file=prompt,
            cwd=plain,
            log=tmp_path / "run.log",
            owner="lte-test",
            real_home=real_home,
            launcher=_capture_launcher(calls),
        )
        assert calls[0]["argv"][-1] == "--from-cwd"

        missing = tmp_path / "does_not_exist"
        assert dispatch._project_root_of(missing) == missing

    def test_lte_hp_06_empty_configured_list_runs_the_previous_command(
        self, tmp_path: Path
    ) -> None:
        """[LTE-EC-05] headless_flags.claude set to [] restores today's dispatch command."""
        dispatch = _dispatch_mod()
        pc = _persona_mod()
        repo = _init_repo(tmp_path / "repo")
        real_home = tmp_path / "real_home"
        real_home.mkdir()
        _write_json(
            repo / ".agents" / "config" / "personas.json",
            {"schema_version": 1, "headless_flags": {"claude": []}},
        )
        prompt = tmp_path / "prompt.txt"
        prompt.write_text("x\n", encoding="utf-8")
        binding = _binding("claude", model="m", effort="none")

        calls: list[dict[str, Any]] = []
        dispatch.run_on_pool(
            binding,
            "write",
            prompt_file=prompt,
            cwd=repo,
            log=tmp_path / "run.log",
            owner="lte-test",
            real_home=real_home,
            launcher=_capture_launcher(calls),
        )
        assert calls[0]["argv"] == pc.build_dispatch_argv(binding, "write")
        assert calls[0]["env"]["D3NEXUS_HEADLESS"] == "1"

    def test_lte_ec_06_direct_dispatch_of_another_cli_keeps_its_argv(
        self, tmp_path: Path
    ) -> None:
        """[LTE-EC-06] A codex dispatch gets no Claude flags yet still carries D3NEXUS_HEADLESS=1."""
        dispatch = _dispatch_mod()
        pc = _persona_mod()
        repo = _init_repo(tmp_path / "repo")
        real_home = tmp_path / "real_home"
        real_home.mkdir()
        prompt = tmp_path / "prompt.txt"
        prompt.write_text("x\n", encoding="utf-8")
        binding = _binding("codex")

        calls: list[dict[str, Any]] = []
        dispatch.run_on_pool(
            binding,
            "write",
            prompt_file=prompt,
            cwd=repo,
            log=tmp_path / "run.log",
            owner="lte-test",
            real_home=real_home,
            launcher=_capture_launcher(calls),
        )
        assert calls[0]["argv"] == pc.build_dispatch_argv(binding, "write")
        assert "--strict-mcp-config" not in calls[0]["argv"]
        assert calls[0]["env"]["D3NEXUS_HEADLESS"] == "1"

    def test_lte_hp_06_both_run_on_pool_sites_forward_real_home(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[LTE-HP-06] run_on_pool hands the caller's real_home, unchanged, to the direct dispatch."""
        dispatch = _dispatch_mod()
        seen: list[Any] = []

        def recorder(binding: Any, mode: str, **kwargs: Any) -> Any:
            _ = (binding, mode)
            seen.append(kwargs["real_home"])
            return dispatch.DispatchResult(
                status="ok",
                profile_used=None,
                attempts=1,
                exit_code=0,
                reason=None,
                report=[],
            )

        monkeypatch.setattr(dispatch, "_dispatch_direct_non_pool", recorder)
        prompt = tmp_path / "prompt.txt"
        prompt.write_text("x\n", encoding="utf-8")
        real_home = tmp_path / "real_home"
        real_home.mkdir()
        for cli in ("claude", "agy"):
            for given in (real_home, str(real_home), None):
                dispatch.run_on_pool(
                    _binding(cli),
                    "write",
                    prompt_file=prompt,
                    cwd=tmp_path,
                    log=tmp_path / "run.log",
                    owner="lte-test",
                    real_home=given,
                )
                assert seen[-1] is given

    def test_lte_ec_06_agy_direct_dispatch_runs_without_claude_flags(
        self, tmp_path: Path
    ) -> None:
        """[LTE-EC-06] An unpooled agy dispatch resolves no Claude flags and still sets D3NEXUS_HEADLESS=1."""
        dispatch = _dispatch_mod()
        pc = _persona_mod()
        repo = _init_repo(tmp_path / "repo")
        real_home = tmp_path / "real_home"
        real_home.mkdir()
        prompt = tmp_path / "prompt.txt"
        prompt.write_text("x\n", encoding="utf-8")
        binding = _binding("agy")

        calls: list[dict[str, Any]] = []
        dispatch.run_on_pool(
            binding,
            "write",
            prompt_file=prompt,
            cwd=repo,
            log=tmp_path / "run.log",
            owner="lte-test",
            real_home=real_home,
            host_profile=None,
            launcher=_capture_launcher(calls),
        )
        assert calls[0]["argv"] == pc.build_dispatch_argv(binding, "write")
        assert calls[0]["env"]["D3NEXUS_HEADLESS"] == "1"

    # ------------------------------------------------- printed argv equals run argv

    def test_lte_hp_06_dev_config_resolve_prints_the_flags(
        self, tmp_path: Path
    ) -> None:
        """[LTE-HP-06] dev_config resolve shows the same argv the dispatch runs, in both formats."""
        pc = _persona_mod()
        repo = _init_repo(tmp_path / "repo")
        home = tmp_path / "home"
        _write_json(
            home / ".d3nexus" / "personas.json",
            {
                "schema_version": 1,
                "overrides": {
                    "programmer": {"model": "claude-sonnet", "effort": "high"}
                },
                "headless_flags": {
                    "claude": ["--strict-mcp-config", "--tools", "Bash"]
                },
            },
        )
        env = {**_git_env(), "HOME": str(home), "REAL_HOME": str(home)}

        def resolve(*args: str) -> str:
            proc = subprocess.run(
                [
                    sys.executable,
                    str(DEV_CONFIG_SCRIPT),
                    "--project-root",
                    str(repo),
                    "resolve",
                    "programmer",
                    *args,
                ],
                env=env,
                capture_output=True,
                text=True,
                check=False,
                timeout=120,
            )
            assert proc.returncode == 0, proc.stderr
            return proc.stdout

        binding = pc.resolve_persona("programmer", repo, real_home=home)
        assert binding.cli == "claude"
        expected = pc.build_dispatch_argv(
            binding,
            "write",
            headless_flags=["--strict-mcp-config", "--tools", "Bash"],
        )
        assert expected[-3:] == ["--strict-mcp-config", "--tools", "Bash"]
        assert resolve("--format", "argv", "--mode", "write").strip() == shlex.join(
            expected
        )
        assert json.loads(resolve("--format", "json"))["argv"] == expected

    def test_lte_hp_06_dev_config_resolve_leaves_other_clis_untouched(
        self, tmp_path: Path
    ) -> None:
        """[LTE-EC-06] dev_config resolve adds no flags to a non-Claude persona."""
        pc = _persona_mod()
        repo = _init_repo(tmp_path / "repo")
        home = tmp_path / "home"
        _write_json(
            home / ".d3nexus" / "personas.json",
            {
                "schema_version": 1,
                "overrides": {"programmer": {"model": "codex-terra", "effort": "high"}},
            },
        )
        env = {**_git_env(), "HOME": str(home), "REAL_HOME": str(home)}
        proc = subprocess.run(
            [
                sys.executable,
                str(DEV_CONFIG_SCRIPT),
                "--project-root",
                str(repo),
                "resolve",
                "programmer",
                "--format",
                "argv",
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
        assert proc.returncode == 0, proc.stderr
        binding = pc.resolve_persona("programmer", repo, real_home=home)
        assert binding.cli == "codex"
        assert proc.stdout.strip() == shlex.join(
            pc.build_dispatch_argv(binding, "write")
        )

    def test_lte_hp_06_brief_prints_the_flags_it_will_run(self, tmp_path: Path) -> None:
        """[LTE-HP-06] The persona brief's Dispatch argv equals the argv that is run."""
        pc = _persona_mod()
        repo = _init_repo(tmp_path / "repo")
        home = tmp_path / "home"
        _write_json(
            home / ".d3nexus" / "personas.json",
            {
                "schema_version": 1,
                "overrides": {
                    "programmer": {"model": "claude-sonnet", "effort": "high"}
                },
                "headless_flags": {
                    "claude": ["--strict-mcp-config", "--tools", "Bash"]
                },
            },
        )
        epic_dir = repo / ".devtool" / "epic" / "demo"
        epic_dir.mkdir(parents=True)
        (epic_dir / "demo.md").write_text("# Epic: Demo\n", encoding="utf-8")
        env = {
            **_git_env(),
            "HOME": str(home),
            "REAL_HOME": str(home),
            "WORKSPACE_ROOT": str(repo),
        }
        env.pop("AGY_PROFILE", None)
        env.pop("ANTIGRAVITY_PROFILE", None)
        proc = subprocess.run(
            [
                sys.executable,
                str(RESUME_SCRIPT),
                "--emit-prompt",
                "brief",
                "--brief-role",
                "task-implementer",
                "--epic",
                "demo",
            ],
            cwd=str(repo),
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
        assert proc.returncode == 0, proc.stderr
        binding = pc.resolve_persona("programmer", repo, real_home=home)
        expected = shlex.join(
            pc.build_dispatch_argv(
                binding,
                "write",
                headless_flags=["--strict-mcp-config", "--tools", "Bash"],
            )
        )
        assert f"Dispatch argv: {expected}" in proc.stdout

    # -------------------------------------------------------------------- hook

    def test_lte_hp_07_session_start_hook_is_silent_for_a_headless_dispatch(
        self,
    ) -> None:
        """[LTE-HP-07] D3NEXUS_HEADLESS=1 makes the hook print {} and exit 0."""
        proc = _run_hook(
            _hook_env(D3NEXUS_HEADLESS="1", CLAUDE_PLUGIN_ROOT=str(REPO_ROOT))
        )
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout) == {}

    def test_lte_ar_03_session_start_hook_is_unchanged_for_interactive_sessions(
        self,
    ) -> None:
        """[LTE-AR-03] Without D3NEXUS_HEADLESS the hook still injects using-superpowers."""
        proc = _run_hook(_hook_env(CLAUDE_PLUGIN_ROOT=str(REPO_ROOT)))
        assert proc.returncode == 0, proc.stderr
        payload = json.loads(proc.stdout)
        text = payload["hookSpecificOutput"]["additionalContext"]
        assert "using-superpowers" in text

        other = _run_hook(
            _hook_env(D3NEXUS_HEADLESS="0", CLAUDE_PLUGIN_ROOT=str(REPO_ROOT))
        )
        assert other.returncode == 0, other.stderr
        assert (
            "using-superpowers"
            in json.loads(other.stdout)["hookSpecificOutput"]["additionalContext"]
        )

    # ------------------------------------------------------------- measurement

    def test_lte_ec_11_measurement_selects_the_cheapest_eligible_flag_set(
        self, tmp_path: Path
    ) -> None:
        """[LTE-EC-11] The cheapest eligible candidate wins; skill-disabling sets are measured, not selected."""
        plan = {
            "baseline": 49000,
            "mcp_off": 31000,
            "tools": 29000,
            "mcp_off_tools": 27000,
            "no_slash_commands": 20000,
            "bare": 9000,
        }
        proc, report, log_path = _run_measure(tmp_path, plan)

        assert proc.returncode == 0, proc.stderr
        assert [c["name"] for c in report["candidates"]] == CANDIDATE_ORDER
        by_name = _by_name(report)
        for name, context in plan.items():
            assert by_name[name]["first_call_context"] == context
            assert by_name[name]["error"] is None
        assert [by_name[n]["eligible"] for n in CANDIDATE_ORDER] == [
            True,
            True,
            True,
            True,
            False,
            False,
        ]
        assert report["selected"] == "mcp_off_tools"
        assert set(report) == {"candidates", "selected"}
        assert by_name["mcp_off_tools"]["flags"] == SHIPPED_FLAGS
        assert by_name["bare"]["flags"] == ["--bare"]
        assert by_name["no_slash_commands"]["flags"] == ["--disable-slash-commands"]
        assert by_name["baseline"]["flags"] == []

        calls = [json.loads(line) for line in log_path.read_text().splitlines()]
        assert len(calls) == 6
        for call, name in zip(calls, CANDIDATE_ORDER, strict=True):
            assert call["argv"] == [
                "-p",
                "--model",
                "claude-sonnet-5-5",
                "--permission-mode",
                "plan",
                "--output-format",
                "json",
                *by_name[name]["flags"],
            ]
            assert call["stdin"] == "Reply with the single word OK."

    def test_lte_ec_11_ties_go_to_the_later_candidate(self, tmp_path: Path) -> None:
        """[LTE-EC-11] Equal context selects the later candidate in the fixed order."""
        plan = {
            "baseline": 50000,
            "mcp_off": 30000,
            "tools": 30000,
            "mcp_off_tools": {"exit": 2},
            "no_slash_commands": 1000,
            "bare": 1000,
        }
        proc, report, _ = _run_measure(tmp_path, plan)
        assert proc.returncode == 0, proc.stderr
        assert report["selected"] == "tools"

    def test_lte_ec_11_model_and_cwd_options_reach_the_cli(
        self, tmp_path: Path
    ) -> None:
        """[LTE-EC-11] --model and --cwd are honoured; --cwd defaults to the current directory."""
        work = tmp_path / "work"
        work.mkdir()
        plan = {name: 30000 for name in CANDIDATE_ORDER}
        proc, _, log_path = _run_measure(
            tmp_path, plan, "--model", "claude-test-1", "--cwd", str(work)
        )
        assert proc.returncode == 0, proc.stderr
        calls = [json.loads(line) for line in log_path.read_text().splitlines()]
        assert {c["cwd"] for c in calls} == {str(work.resolve())}
        assert all(c["argv"][2] == "claude-test-1" for c in calls)

    def test_lte_fr_07_a_rejected_flag_set_is_recorded_and_never_selected(
        self, tmp_path: Path
    ) -> None:
        """[LTE-FR-07] A candidate whose CLI exits 2 is ineligible with an error string."""
        plan = {
            "baseline": 49000,
            "mcp_off": 31000,
            "tools": 40000,
            "mcp_off_tools": {"exit": 2, "stderr": "error: unknown option"},
            "no_slash_commands": 20000,
            "bare": {"exit": 1, "stdout": "Not logged in"},
        }
        proc, report, _ = _run_measure(tmp_path, plan)

        assert proc.returncode == 0, proc.stderr
        by_name = _by_name(report)
        rejected = by_name["mcp_off_tools"]
        assert rejected["eligible"] is False
        assert rejected["first_call_context"] is None
        assert isinstance(rejected["error"], str) and rejected["error"]
        assert "exit 2" in rejected["error"]
        assert "unknown option" in rejected["error"]
        assert "Not logged in" in by_name["bare"]["error"]
        assert report["selected"] == "mcp_off"

    def test_lte_fr_07_no_measurable_candidate_exits_1_with_null_selection(
        self, tmp_path: Path
    ) -> None:
        """[LTE-FR-07] When the CLI rejects every candidate the script exits 1 and selected is null."""
        plan = {name: {"exit": 2} for name in CANDIDATE_ORDER}
        proc, report, _ = _run_measure(tmp_path, plan)

        assert proc.returncode == 1
        assert report["selected"] is None
        assert len(report["candidates"]) == 6
        assert all(
            c["eligible"] is False and isinstance(c["error"], str)
            for c in report["candidates"]
        )

    @pytest.mark.parametrize(
        ("spec", "needle"),
        [
            ({"stdout": "this is not json"}, "unparseable"),
            ({"stdout": "[1, 2]"}, "unparseable"),
            ({"stdout": json.dumps({"is_error": True, "result": "boom"})}, "boom"),
            ({"stdout": json.dumps({"is_error": False, "result": "OK"})}, "usage"),
            (
                {"stdout": json.dumps({"usage": {"input_tokens": "ten"}})},
                "input_tokens",
            ),
            ({"stdout": json.dumps({"usage": {"input_tokens": True}})}, "input_tokens"),
        ],
        ids=[
            "not-json",
            "not-an-object",
            "is-error",
            "no-usage",
            "string-counter",
            "bool-counter",
        ],
    )
    def test_lte_fr_07_unusable_output_makes_the_candidate_ineligible(
        self, tmp_path: Path, spec: dict[str, Any], needle: str
    ) -> None:
        """[LTE-FR-07] Output that is not a usable JSON result records an error and is never selected."""
        plan: dict[str, Any] = {name: 30000 for name in CANDIDATE_ORDER}
        plan["mcp_off_tools"] = spec
        plan["tools"] = 45000
        proc, report, _ = _run_measure(tmp_path, plan)

        assert proc.returncode == 0, proc.stderr
        candidate = _by_name(report)["mcp_off_tools"]
        assert candidate["eligible"] is False
        assert candidate["first_call_context"] is None
        assert needle in candidate["error"]
        assert report["selected"] == "mcp_off"

    def test_lte_fr_07_missing_cli_is_recorded_for_every_candidate(
        self, tmp_path: Path
    ) -> None:
        """[LTE-FR-07] A CLI that cannot be started yields an error per candidate and exit 1."""
        out = tmp_path / "baseline.json"
        proc = subprocess.run(
            [
                sys.executable,
                str(MEASURE_SCRIPT),
                "--cli",
                str(tmp_path / "no_such_cli"),
                "--out",
                str(out),
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
        report = json.loads(out.read_text(encoding="utf-8"))
        assert proc.returncode == 1
        assert report["selected"] is None
        assert all("cannot run" in c["error"] for c in report["candidates"])

    def test_lte_fr_07_a_candidate_that_times_out_is_ineligible(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[LTE-FR-07] A candidate exceeding the timeout is recorded as an error and never selected."""
        measure = _measure_mod()
        monkeypatch.setattr(measure, "TIMEOUT_SECONDS", 4)
        plan: dict[str, Any] = {name: 30000 for name in CANDIDATE_ORDER}
        plan["mcp_off_tools"] = {"sleep": 60}
        plan["tools"] = 45000
        stub, _ = _stub_cli(tmp_path, plan)
        out = tmp_path / "baseline.json"

        code = measure.main(["--cli", str(stub), "--out", str(out)])

        report = json.loads(out.read_text(encoding="utf-8"))
        candidate = _by_name(report)["mcp_off_tools"]
        assert code == 0
        assert candidate["eligible"] is False
        assert "timed out after 4s" in candidate["error"]
        assert report["selected"] == "mcp_off"

    def test_lte_ec_11_out_is_required(self, tmp_path: Path) -> None:
        """[LTE-EC-11] The measurement script refuses to run without --out."""
        proc = subprocess.run(
            [sys.executable, str(MEASURE_SCRIPT), "--cli", str(tmp_path / "x")],
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert proc.returncode == 2
        assert "--out" in proc.stderr
