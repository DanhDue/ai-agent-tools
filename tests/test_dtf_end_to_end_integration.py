"""Tier C integration tests for Task 09 of dispatch_truthfulness: skill texts, registration and acceptance.

Covers BDD Scenarios:
- DTF-HP-09: one wave shows a finished, an empty and an out-of-scope worker as three different results
- DTF-EC-09: the skill texts state the new rules within their limits
- DTF-ST-09: a lost worker's work is saved and handed to the next worker
- DTF-AR-09: the new suites are registered and the change log names every change
- DTF-FR-09: a takeover after a quota limit is still checked against the list
"""

from __future__ import annotations

from collections.abc import Callable
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
from types import SimpleNamespace
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEV_CONFIG_SCRIPT = SCRIPTS_DIR / "dev_config.py"
RESUME_SCRIPT = SCRIPTS_DIR / "resume_context.py"
VERIFY_SH = SCRIPTS_DIR / "verify.sh"
CHANGELOG = REPO_ROOT / "CHANGELOG.md"
POOL_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "dev-implementation"
    / "resources"
    / "scripts"
    / "manage_worker_pool.py"
)

EPIC_DIR = "demo_epic"
EPIC_SLUG = "demo-epic"
POOL_TASK = "task_02_x"
WAVE_TASKS = ("task_01_a", "task_02_b", "task_03_c")
SAVED_PREFIX = "refs/d3nexus/saved/"
SUBPROCESS_TIMEOUT_SECONDS = 90
IMPLEMENTATION_WORD_LIMIT = 4470
REGISTRY_SECTION = "64"
NOTE_MARKER = "RESUME NOTE"
QUOTA_LIMIT = (1, "", "RESOURCE_EXHAUSTED: quota exceeded")
DONE = (0, "Done.\n", "")
AMBIENT_VARS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "AGY_PROFILE",
    "ANTIGRAVITY_PROFILE",
)
SUITE_ENTRY = re.compile(r'\(\s*"(\d+)",\s*"(?:unittest|pytest|script)",\s*"([^"]+)"')

# What a stub claude shares: the prompt, read from stdin as a real CLI reads it.
STUB_PRELUDE = r"""
import os
import sys

prompt = sys.stdin.read() + " ".join(sys.argv[1:])


def write(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w") as handle:
        handle.write(text)
"""

# The stub of the wave: its behaviour comes from one word of the prompt.
WAVE_STUB_BODY = r"""
if "WRITE-INSIDE" in prompt:
    write("src/a.py", "VALUE = 2\n")
    print('{"status": "DONE"}')
elif "WRITE-OUTSIDE" in prompt:
    write("src/b.py", "OTHER = 1\n")
    print('{"status": "DONE"}')
"""

SKILL_TOKENS: dict[str, tuple[str, ...]] = {
    "skills/dev-implementation/SKILL.md": ("[dispatch-wave] slot=", "--require-json"),
    "skills/dev-implementation/references/worker-execution-rules.md": (
        "refs/d3nexus/saved/",
        "git merge --squash",
        "scope_violation",
    ),
    "skills/dev-config/SKILL.md": (
        "no_output",
        "no_summary",
        "scope_violation",
        "--allowed",
        "D3NEXUS_DISK_SLOT_GB",
        "D3NEXUS_WORKER_DIR",
    ),
    "skills/dev-lifecycle/references/orchestration-roles.md": (
        "no_output",
        "scope_violation",
    ),
    "skills/cross-model-review/SKILL.md": ("permission_denied_plan_mode",),
}
CHANGELOG_TOKENS = (
    "no_output",
    "scope_violation",
    "--reuse-receipt-since",
    "refs/d3nexus/saved/",
    "D3NEXUS_DISK_SLOT_GB",
    "permission_denied_plan_mode",
)


@pytest.fixture(autouse=True)
def real_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The temporary home: `REAL_HOME` and `HOME` both name it, so no test reaches the host's state."""
    home = tmp_path / "temporary_home"
    home.mkdir()
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for name in (
        *AMBIENT_VARS,
        "D3NEXUS_AGY_DIRECT_LOCK_HELD",
        "D3NEXUS_DISPATCH_MIN_FREE_DISK_GB",
        "D3NEXUS_IDLE_TIMEOUT_SECONDS",
        "D3NEXUS_DISK_SLOT_GB",
    ):
        monkeypatch.delenv(name, raising=False)
    return home


def _child_env(*, bin_dir: Path | None = None) -> dict[str, str]:
    """The environment of a started command: the test's own, and a stub folder first on the `PATH`."""
    env = {k: v for k, v in os.environ.items() if k not in AMBIENT_VARS}
    if bin_dir is not None:
        env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"
    return env


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=_child_env(),
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    return done.stdout.rstrip("\n")


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _write_stub_claude(bin_dir: Path, body: str) -> None:
    """An executable `claude` that reads its prompt and then runs `body`."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    stub = bin_dir / "claude"
    stub.write_text(
        f"#!{sys.executable}\n{STUB_PRELUDE}{body}",
        encoding="utf-8",
    )
    stub.chmod(0o755)


def _make_epic_repo(base: Path) -> tuple[Path, Path]:
    """A repo with the committed persona config `all-claude`, `src/a.py`, and the epic worktree `.worktrees/demo_epic`."""
    repo = base / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "DTF Test User")
    _git(repo, "config", "user.email", "dtf@example.invalid")
    _write_text(
        repo / ".gitignore",
        ".worktrees/\n.devtool/.memory.lock\n.devtool/state/\n.devtool/logs/\nbuild/\n",
    )
    _write_text(
        repo / ".agents" / "config" / "personas.json",
        json.dumps({"schema_version": 1, "active_preset": "all-claude"}) + "\n",
    )
    _write_text(repo / "src" / "a.py", "VALUE = 1\n")
    _write_text(repo / "README.md", "base\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Initial commit")
    main_wt = repo / ".worktrees" / EPIC_DIR
    main_wt.parent.mkdir(parents=True, exist_ok=True)
    _git(repo, "worktree", "add", "-q", str(main_wt), "-b", f"epic/{EPIC_SLUG}", "main")
    return repo, main_wt


def _task_text(task: str, allowed: tuple[str, ...]) -> str:
    """A small task file: the `Allowed files:` list is what the scope check of a dispatch reads."""
    lines = ["---", f'id: "{task}"', 'status: "todo"', "---", "", f"# {task}"]
    lines += ["", "## Files", "", "Allowed files:"]
    lines += [f"- `{pattern}`" for pattern in allowed]
    return "\n".join(lines) + "\n"


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _wait_for(check: Callable[[], bool], seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.05)
    return check()


def _end_recorded_stub(pid_file: Path) -> None:
    """End the process whose id `pid_file` holds, read now: a stub may have started after a wait for it failed."""
    _wait_for(lambda: pid_file.is_file() and pid_file.read_text().strip().isdigit(), 2)
    if not pid_file.is_file():
        return
    text = pid_file.read_text().strip()
    if text.isdigit() and _pid_alive(int(text)):
        os.kill(int(text), signal.SIGKILL)


def test_dtf_hp_09_one_wave_shows_a_finished_an_empty_and_an_out_of_scope_worker_as_three_different_results(
    tmp_path: Path,
) -> None:
    """[DTF-HP-09] [Tier C - Integration] one wave shows a finished, an empty and an out-of-scope worker as three different results."""
    repo, _main_wt = _make_epic_repo(tmp_path)
    for task in WAVE_TASKS:
        _write_text(
            repo / ".devtool" / "epic" / EPIC_DIR / f"{task}.md",
            _task_text(task, ("src/a.py",)),
        )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Add the task files of the wave")
    words = ("WRITE-INSIDE", "PRINT-NOTHING", "WRITE-OUTSIDE")
    jobs = []
    for number, (task, word) in enumerate(zip(WAVE_TASKS, words), start=1):
        slot = repo / ".worktrees" / f"{EPIC_DIR}-slot-{number}"
        _git(repo, "worktree", "add", "-q", str(slot), "-b", f"slot-{number}", "main")
        prompt = tmp_path / f"prompt{number}.md"
        _write_text(prompt, f"{word}: do the task\n")
        jobs.append(
            {
                "slot": number,
                "task": task,
                "prompt_file": str(prompt),
                "cwd": str(slot),
                "log": str(tmp_path / f"slot{number}.log"),
            }
        )
    jobs_file = tmp_path / "wave.json"
    _write_text(jobs_file, json.dumps(jobs))
    bin_dir = tmp_path / "bin"
    _write_stub_claude(bin_dir, WAVE_STUB_BODY)
    env = _child_env(bin_dir=bin_dir)
    env["D3NEXUS_DISK_MIN_GB"] = "0"
    env["D3NEXUS_DISK_WARN_GB"] = "0"

    proc = subprocess.run(
        [
            sys.executable,
            str(DEV_CONFIG_SCRIPT),
            "--project-root",
            str(repo),
            "dispatch-wave",
            "--persona",
            "programmer",
            "--mode",
            "write",
            "--jobs-file",
            str(jobs_file),
            "--require-json",
            "--epic",
            EPIC_DIR,
            "--wave",
            "1",
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=SUBPROCESS_TIMEOUT_SECONDS,
    )

    assert proc.returncode == 1, (proc.stdout, proc.stderr)
    lines = [
        line for line in proc.stderr.splitlines() if line.startswith("[dispatch-wave]")
    ]
    assert len(lines) == 3, proc.stderr
    for number, (task, status) in enumerate(
        zip(WAVE_TASKS, ("ok", "no_output", "scope_violation")), start=1
    ):
        matching = [
            line for line in lines if line.startswith(f"[dispatch-wave] slot={number} ")
        ]
        assert len(matching) == 1, lines
        assert f" task={task} " in matching[0], matching[0]
        assert f" status={status} " in matching[0], matching[0]
    report = json.loads(proc.stdout)
    assert [result["slot"] for result in report["results"]] == [1, 2, 3]
    assert [result["result"]["status"] for result in report["results"]] == [
        "ok",
        "no_output",
        "scope_violation",
    ]
    assert [result["exit_code"] for result in report["results"]] == [0, 1, 1]


def _emit_prompt(tmp_path: Path, mode: str) -> str:
    """The text that `resume_context.py --emit-prompt <mode>` prints, from a folder of its own."""
    home = tmp_path / "prompt_home"
    home.mkdir(exist_ok=True)
    workspace = tmp_path / "prompt_workspace"
    workspace.mkdir(exist_ok=True)
    env = _child_env()
    env.update(
        {
            "HOME": str(home),
            "REAL_HOME": str(home),
            "WORKSPACE_ROOT": str(workspace),
            "USER": "nobody",
        }
    )
    proc = subprocess.run(
        [
            sys.executable,
            str(RESUME_SCRIPT),
            "--emit-prompt",
            mode,
            "--epic",
            EPIC_SLUG,
        ],
        cwd=workspace,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=SUBPROCESS_TIMEOUT_SECONDS,
    )
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


def _dispatch_commands(prompt: str) -> list[str]:
    """Each `dev_config.py dispatch` and `dispatch-wave` command of `prompt`, up to the closing backtick."""
    return re.findall(r"`python3 \S*dev_config\.py dispatch(?:-wave)?\s[^`]*`", prompt)


def test_dtf_ec_09_skill_texts_state_the_new_rules_within_their_limits(
    tmp_path: Path,
) -> None:
    """[DTF-EC-09] [Tier C - Integration] the skill texts state the new rules within their limits."""
    texts = {
        name: (REPO_ROOT / name).read_text(encoding="utf-8") for name in SKILL_TOKENS
    }
    for name, tokens in SKILL_TOKENS.items():
        for token in tokens:
            assert token in texts[name], f"{name} does not name {token!r}"
    implementation_words = len(texts["skills/dev-implementation/SKILL.md"].split())
    assert implementation_words <= IMPLEMENTATION_WORD_LIMIT, implementation_words

    prompts = {
        mode: _emit_prompt(tmp_path, mode)
        for mode in ("implement", "cross-review", "finish")
    }
    for mode, prompt in prompts.items():
        commands = _dispatch_commands(prompt)
        assert commands, f"the {mode} prompt holds no dispatch command"
        for command in commands:
            assert "--require-json" in command, f"{mode}: {command}"
    assert "--task <task_id> --slot <n>" in prompts["implement"]
    write_fixers = [
        command
        for command in _dispatch_commands(prompts["cross-review"])
        if "--mode write" in command
    ]
    assert len(write_fixers) == 2, write_fixers
    for command in write_fixers:
        assert "--allowed <glob>" in command, command


def _start_lost_worker(slot: Path, project: Path, tmp_path: Path) -> SimpleNamespace:
    """Start a write dispatch in `slot` whose stub writes `half.txt` and sleeps; return the process and the stub id."""
    prompt = tmp_path / "first_prompt.md"
    _write_text(prompt, "do the task\n")
    pid_file = tmp_path / "first_stub.pid"
    bin_dir = tmp_path / "bin_first"
    _write_stub_claude(
        bin_dir,
        "import time\n"
        'write("half.txt", "half of the work\\n")\n'
        f"write({str(pid_file)!r}, str(os.getpid()))\n"
        "time.sleep(120)\n"
        'print("Done.")\n',
    )
    dispatch = subprocess.Popen(
        [
            sys.executable,
            str(DEV_CONFIG_SCRIPT),
            "--project-root",
            str(project),
            "dispatch",
            "--persona",
            "programmer",
            "--mode",
            "write",
            "--prompt-file",
            str(prompt),
            "--cwd",
            str(slot),
            "--log",
            str(tmp_path / "first.log"),
            "--epic",
            EPIC_DIR,
            "--task",
            POOL_TASK,
            "--slot",
            "1",
        ],
        env=_child_env(bin_dir=bin_dir),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    return SimpleNamespace(dispatch=dispatch, pid_file=pid_file)


def _run_pool(
    main_wt: Path, command: str, *args: str
) -> subprocess.CompletedProcess[str]:
    env = _child_env()
    env["WORKSPACE_ROOT"] = str(main_wt)
    return subprocess.run(
        [
            sys.executable,
            "-B",
            str(POOL_SCRIPT),
            command,
            "--epic-dir",
            EPIC_DIR,
            "--epic-slug",
            EPIC_SLUG,
            *args,
        ],
        cwd=main_wt,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


def test_dtf_st_09_a_lost_workers_work_is_saved_and_handed_to_the_next_worker(
    tmp_path: Path,
) -> None:
    """[DTF-ST-09] [Tier C - Integration] a lost worker's work is saved and handed to the next worker."""
    repo, main_wt = _make_epic_repo(tmp_path)
    assert _run_pool(main_wt, "init", "--pool-size", "1").returncode == 0
    started = _run_pool(main_wt, "sync", "--slot", "1", "--task", POOL_TASK)
    assert started.returncode == 0, started.stderr
    slot = repo / ".worktrees" / f"{EPIC_DIR}-slot-1"
    assert slot.is_dir()

    lost = _start_lost_worker(slot, repo, tmp_path)
    stub_ended = False
    try:
        assert _wait_for(
            lambda: (
                lost.pid_file.is_file() and lost.pid_file.read_text().strip().isdigit()
            ),
            30,
        ), "the first stub did not start"
        stub_pid = int(lost.pid_file.read_text().strip())
        workers = Path(os.environ["D3NEXUS_WORKER_DIR"])
        assert _wait_for(
            lambda: workers.is_dir() and any(workers.glob("*.json")), 10
        ), "no worker record appeared while the first stub ran"
        os.kill(lost.dispatch.pid, signal.SIGKILL)
        lost.dispatch.wait(timeout=10)
        assert _pid_alive(stub_pid), "the first stub ended with its dispatch"

        reset = _run_pool(
            main_wt,
            "sync",
            "--slot",
            "1",
            "--task",
            POOL_TASK,
            "--status",
            "working",
            "--force-reset",
        )

        out = reset.stdout + reset.stderr
        assert reset.returncode == 0, out
        assert _wait_for(lambda: not _pid_alive(stub_pid), 10), out
        stub_ended = True  # its id may belong to another process by now
        saved = re.findall(
            rf"^saved: ({re.escape(SAVED_PREFIX)}\S+)$", out, re.MULTILINE
        )
        assert len(saved) == 1, out
        ref = saved[0]
        assert ref.startswith(f"{SAVED_PREFIX}{EPIC_DIR}/{POOL_TASK}/"), ref

        brief = _emit_brief(repo, POOL_TASK)
        assert brief.returncode == 0, brief.stderr
        assert ref in brief.stdout
        assert _git(slot, "show", f"{ref}:half.txt") == "half of the work"

        second_bin = tmp_path / "bin_second"
        _write_stub_claude(second_bin, 'print("Done.")\n')
        second = subprocess.run(
            [
                sys.executable,
                str(DEV_CONFIG_SCRIPT),
                "--project-root",
                str(repo),
                "dispatch",
                "--persona",
                "programmer",
                "--mode",
                "write",
                "--prompt-file",
                str(tmp_path / "first_prompt.md"),
                "--cwd",
                str(slot),
                "--log",
                str(tmp_path / "second.log"),
                "--epic",
                EPIC_DIR,
                "--task",
                POOL_TASK,
                "--slot",
                "1",
            ],
            env=_child_env(bin_dir=second_bin),
            capture_output=True,
            text=True,
            check=False,
            timeout=SUBPROCESS_TIMEOUT_SECONDS,
        )
        assert second.returncode == 0, (second.stdout, second.stderr)
        assert json.loads(second.stdout)["status"] == "ok"
    finally:
        if lost.dispatch.poll() is None:
            os.kill(lost.dispatch.pid, signal.SIGKILL)
            lost.dispatch.wait(timeout=10)
        if not stub_ended:
            _end_recorded_stub(lost.pid_file)


def _emit_brief(repo: Path, task: str) -> subprocess.CompletedProcess[str]:
    env = _child_env()
    env["WORKSPACE_ROOT"] = str(repo)
    return subprocess.run(
        [
            sys.executable,
            "-B",
            str(RESUME_SCRIPT),
            "--emit-prompt",
            "brief",
            "--brief-role",
            "task-implementer",
            "--epic",
            EPIC_SLUG,
            "--epic-dir",
            EPIC_DIR,
            "--task",
            task,
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


def _changelog_entry() -> str:
    """The section `1.48.0` once released, before that `Unreleased`, up to the rule that ends it."""
    text = CHANGELOG.read_text(encoding="utf-8")
    heading = "\n## 1.48.0" if "\n## 1.48.0" in text else "\n## Unreleased"
    start = text.index(heading)
    end = text.index("\n---\n", start)
    return text[start:end]


def test_dtf_ar_09_the_new_suites_are_registered_and_the_change_log_names_every_change() -> (
    None
):
    """[DTF-AR-09] [Tier C - Integration] the new suites are registered and the change log names every change."""
    suites = sorted(
        path.relative_to(REPO_ROOT).as_posix()
        for path in (REPO_ROOT / "tests").glob("test_dtf_*.py")
    )
    assert "tests/test_dtf_end_to_end_integration.py" in suites
    assert len(suites) >= 9, suites

    code = "\n".join(
        line
        for line in VERIFY_SH.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("#")
    )
    registered: dict[str, list[str]] = {}
    for section, path in SUITE_ENTRY.findall(code):
        if path.startswith("tests/test_dtf_"):
            registered.setdefault(path, []).append(section)
    assert registered == {suite: [REGISTRY_SECTION] for suite in suites}

    entry = _changelog_entry()
    for token in CHANGELOG_TOKENS:
        assert token in entry, f"the change log entry does not name {token!r}"


class _TakeoverLauncher:
    """A launcher that meets a quota limit first, then writes `src/b.py` and says `Done.`; it keeps every prompt."""

    def __init__(self, repo: Path) -> None:
        self.repo = repo
        self.prompts: list[str] = []

    def __call__(
        self, argv: list[str], *, stdin_text: str = "", **_kwargs: Any
    ) -> tuple[int, str, str]:
        self.prompts.append(stdin_text)
        if len(self.prompts) == 1:
            return QUOTA_LIMIT
        _write_text(self.repo / "src" / "b.py", "B = 1\n")
        return DONE


def _healthy_fetcher(_profile: str) -> dict[str, Any]:
    return {
        "status": "ACTIVE",
        "gemini5h": {"fraction": 0.90, "resetTime": "2026-11-17T14:00:00Z"},
        "geminiWeekly": {"fraction": 0.80, "resetTime": "2026-11-22T00:00:00Z"},
    }


def test_dtf_fr_09_a_takeover_after_a_quota_limit_is_still_checked_against_the_list(
    tmp_path: Path, real_home: Path
) -> None:
    """[DTF-FR-09] [Tier C - Integration] a takeover after a quota limit is still checked against the list."""
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    import agy_dispatch
    import agy_profile_pool
    import persona_config

    for name in ("prof_a", "prof_b"):
        (real_home / "antigravity_homes" / name).mkdir(parents=True)
    _write_text(
        real_home / ".d3nexus" / "agy_profiles.json",
        json.dumps(
            {
                "schema_version": 1,
                "pool": [
                    {"profile": "prof_a", "priority": 1},
                    {"profile": "prof_b", "priority": 2},
                ],
                "lease_ttl_seconds": 180,
                "heartbeat_seconds": 30,
                "exhausted_recheck_seconds": 600,
                "agy_extra_args": [],
            },
            indent=2,
        )
        + "\n",
    )
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "DTF Test User")
    _git(repo, "config", "user.email", "dtf@example.invalid")
    _write_text(repo / "src" / "a.py", "VALUE = 1\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Initial commit")
    prompt = tmp_path / "prompt.txt"
    _write_text(prompt, "Do the task.")
    launcher = _TakeoverLauncher(repo)

    res = agy_dispatch.run_on_pool(
        persona_config.resolve_persona("programmer", repo, real_home=real_home),
        "write",
        prompt_file=prompt,
        cwd=repo,
        log=tmp_path / "run.log",
        owner={"repo": "repo", "epic": "", "task": "t1", "slot": 1, "role": "runner"},
        real_home=real_home,
        host_profile="host_x",
        launcher=launcher,
        fetcher=_healthy_fetcher,
        resident_probe=lambda _p: False,
        preflight=lambda: 0,
        allowed=("src/a.py",),
    )

    assert res.attempts == 2
    assert res.status == "scope_violation"
    assert res.exit_code == 1
    assert any("outside Allowed files: src/b.py" in line for line in res.report), (
        res.report
    )
    assert launcher.prompts[1].startswith(NOTE_MARKER)
    leases = json.loads(
        agy_profile_pool.leases_file_path(real_home).read_text(encoding="utf-8")
    )
    for name, record in leases["profiles"].items():
        assert record.get("leases", []) == [], name
    workers = Path(os.environ["D3NEXUS_WORKER_DIR"])
    assert not workers.is_dir() or list(workers.glob("*.json")) == []
