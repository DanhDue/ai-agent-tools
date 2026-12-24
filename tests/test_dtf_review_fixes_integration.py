"""Tier C integration tests for the fix round that follows the nine tasks of dispatch_truthfulness.

Each test pins one finding of the task reviews: the answer judge, the refusal of an agy reviewer,
the worker records, the saved work of a slot, the scope check of a dispatch and the disk need of a
wave. No test reaches the real `~/.d3nexus/`, a profile folder or a real agent CLI.
"""

from __future__ import annotations

from collections.abc import Iterator
import os
from pathlib import Path
import signal
import subprocess
import sys
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEV_IMPL_SCRIPTS_DIR = (
    REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
)
RUNNER_SCRIPTS_DIR = REPO_ROOT / "skills" / "dev-lifecycle" / "resources" / "scripts"
for _path in (str(REPO_ROOT / "tests"), str(DEV_IMPL_SCRIPTS_DIR), str(SCRIPTS_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

REFUSAL_LINE = (
    'jetski: no output produced — a tool required the "read_file" permission '
    "that headless mode cannot prompt for, so it was auto-denied."
)
SLEEPER_SOURCE = "import time; time.sleep(120)"
AMBIENT_VARS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "AGY_PROFILE",
    "ANTIGRAVITY_PROFILE",
)
_REVIEW_HOOKS = (
    "_pool_override",
    "_quota_fetcher_override",
    "_launcher_override",
    "_preflight_override",
    "_binary_resolver_override",
    "_resident_probe_override",
)


@pytest.fixture(autouse=True)
def real_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The temporary home: `REAL_HOME` and `HOME` name it, so no test reaches the host's state.

    The conftest of the suite gives every test its own lock, quota and worker folders.
    """
    home = tmp_path / "temporary_home"
    home.mkdir()
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    for name in (
        *AMBIENT_VARS,
        "D3NEXUS_AGY_DIRECT_LOCK_HELD",
        "D3NEXUS_DISPATCH_MIN_FREE_DISK_GB",
        "D3NEXUS_IDLE_TIMEOUT_SECONDS",
        "D3NEXUS_DISK_SLOT_GB",
    ):
        monkeypatch.delenv(name, raising=False)
    # The free space of the host is not under test: with `0` the disk floors never block or warn.
    monkeypatch.setenv("D3NEXUS_DISK_MIN_GB", "0")
    monkeypatch.setenv("D3NEXUS_DISK_WARN_GB", "0")
    return home


@pytest.fixture
def review_hooks() -> Iterator[None]:
    """Clear the launcher and pool hooks that the review runner keeps at module level."""
    try:
        yield
    finally:
        import run_external_review as rer

        for attr in _REVIEW_HOOKS:
            if hasattr(rer, attr):
                setattr(rer, attr, None)


def _answer() -> ModuleType:
    import _dispatch_answer

    return _dispatch_answer


def _agy_dispatch() -> ModuleType:
    import agy_dispatch

    return agy_dispatch


def _worker_records() -> ModuleType:
    import _worker_records

    return _worker_records


def _lifecycle_runner() -> ModuleType:
    for path in (str(DEV_IMPL_SCRIPTS_DIR), str(RUNNER_SCRIPTS_DIR)):
        if path not in sys.path:
            sys.path.insert(0, path)
    import lifecycle_runner as runner_module

    return runner_module


def _dev_config() -> ModuleType:
    import dev_config

    return dev_config


def _wave_disk() -> ModuleType:
    import wave_disk

    return wave_disk


def _pool_module() -> Any:
    import manage_worker_pool

    return manage_worker_pool


def _spawn_sleeper() -> subprocess.Popen[bytes]:
    """A process of its own session that sleeps; the test that starts it ends it by its process id."""
    return subprocess.Popen(
        [sys.executable, "-c", SLEEPER_SOURCE],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def _end_process(proc: subprocess.Popen[Any]) -> None:
    """End exactly this process and reap it; a process that has ended already is left alone."""
    if proc.poll() is None:
        os.kill(proc.pid, signal.SIGKILL)
    proc.wait(timeout=10)


# --- The answer judge (F-01) -------------------------------------------------------------------


def test_a_deeply_nested_answer_is_no_json_object_and_not_a_traceback() -> None:
    """`json.loads` raises `RecursionError` for deep nesting: the text holds no JSON object."""
    answer = _answer()
    nested = "[" * 200_000

    assert answer.has_json_object(nested) is False
    assert answer.has_json_object(f"```json\n{nested}\n```") is False
    assert answer.classify_answer(nested, "", require_json=True) == (
        "no_summary",
        "no_json_object",
    )
    assert answer.classify_answer('{"status": "ok"}', "", require_json=True) == (
        "ok",
        None,
    )


def test_the_report_of_a_wrong_answer_quotes_the_stream_that_explains_it() -> None:
    """`no_summary` and `empty_reply` quote stderr only; `permission_denied` quotes the refusal and not stderr."""
    judge = _agy_dispatch()._judge_answer

    status, reason, report = judge(
        "The reply is prose.\n",
        "stderr note\n",
        require_json=True,
        teardown_warnings=[],
    )
    assert (status, reason) == ("no_summary", "no_json_object")
    assert report == ["no_summary: no_json_object", "stderr note"]

    status, reason, report = judge(
        " \n", "boom detail\n", require_json=False, teardown_warnings=["warned"]
    )
    assert (status, reason) == ("no_output", "empty_reply")
    assert report == ["no_output: empty_reply", "boom detail", "warned"]

    for out, err in ((REFUSAL_LINE + "\n", "stderr note\n"), ("", REFUSAL_LINE + "\n")):
        status, reason, report = judge(
            out, err, require_json=False, teardown_warnings=[]
        )
        assert (status, reason) == ("no_output", "permission_denied")
        assert report[0] == "no_output: permission_denied"
        assert REFUSAL_LINE in report
        assert "stderr note" not in report


# --- The refusal of an agy reviewer (F-02) -----------------------------------------------------


def test_only_an_agy_reply_that_quotes_the_refusal_is_a_refusal() -> None:
    """The marker is agy's own text: a codex or claude reply that quotes it is a review without a verdict."""
    import run_external_review as rer

    refusal = REFUSAL_LINE + "\n"
    reasons = {}
    for provider in ("agy", "codex", "claude", "kiro", "ollama"):
        cls = rer.classify_review_attempt(0, "", refusal, [], provider=provider)
        reasons[provider] = cls.kind
    assert reasons == {
        "agy": "permission_denied_plan_mode",
        "codex": "bad_review",
        "claude": "bad_review",
        "kiro": "bad_review",
        "ollama": "bad_review",
    }
    # A caller that names no provider keeps the answer it always had.
    assert rer.classify_review_attempt(0, "", refusal, []).kind == (
        "permission_denied_plan_mode"
    )


def test_the_critic_classifier_follows_the_provider_of_its_candidate(
    tmp_path: Path,
) -> None:
    """A critic candidate that is not agy is never labelled an agy refusal."""
    import run_external_review as rer

    eligibility: Any = SimpleNamespace(
        design_models=[], design_family=[], design_model_source="hld"
    )
    kinds = {}
    for provider in ("agy", "codex"):
        candidate = SimpleNamespace(
            provider=provider, model_id="m", family="f", profile=None
        )
        classify, _finish = rer._critic_hooks(
            tmp_path, "demo", "a" * 40, candidate, eligibility, "code"
        )
        kinds[provider] = classify(0, "", REFUSAL_LINE + "\n", []).kind
    assert kinds == {"agy": "permission_denied_plan_mode", "codex": "bad_review"}


def test_a_codex_reviewer_that_quotes_the_marker_is_not_skipped_as_a_refusal(
    tmp_path: Path, review_hooks: None
) -> None:
    """Through the runner: the same reply ends as a missing verdict for codex and as a refusal for agy."""
    import test_dtf_external_review_refusal_integration as refusal

    mrtr = refusal._mrtr()
    home = tmp_path / "home"
    mrtr._write_personas(home, priority=["agy", "codex"])
    repo = mrtr._init_epic_repo(tmp_path)
    refusal._install_launcher(lambda _provider: (0, "", REFUSAL_LINE + "\n"))

    codex_rc, _out, codex_err = mrtr._run_rer(
        repo, home, [*refusal._PRINCIPAL, "--cli", "codex"]
    )
    agy_rc, _out, agy_err = mrtr._run_rer(
        repo, home, [*refusal._PRINCIPAL, "--cli", "agy"]
    )

    assert codex_rc == 2, codex_err
    assert "agy refused a tool in plan mode" not in codex_err
    assert "completed exit 0 output missing Verdict line" in codex_err
    assert agy_rc == 2, agy_err
    assert "agy refused a tool in plan mode" in agy_err
