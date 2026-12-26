"""A skipped provider names the reset of each window that blocks it (epic gate_message_truthfulness).

Covers BDD Scenarios:
- GMT-HP-03: An exhausted Codex account names the reset of the weekly window
- GMT-EC-03: Each provider names every window that blocks, with its own reset
- GMT-EC-04: An exhausted account without an empty window says that the reset is unknown
- GMT-AR-02: Exit code 3 carries the reset hints to the reader
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import sys
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest import mock

import pytest

import rvi_support as rs

# Window times and the text that the hint prints for each.
TIMED = {"resetTimeLocal": "15:00", "countdown": "⏱ 2h 10m"}
TIMED_TEXT = "resets=15:00 (2h 10m)"
DATED = {"resetTime": "2026-12-27T06:00:00Z"}
DATED_TEXT = "resets=2026-12-27T06:00:00Z"
COUNTED = {"countdown": "3d 4h"}
COUNTED_TEXT = "resets=3d 4h"
# The time at the top level of the quota data.
TOP = {"resetTimeLocal": "09:00", "remainingCountdown": "5h 00m"}
TOP_TEXT = "resets=09:00 (5h 00m)"

Case = tuple[str, "str | None", dict[str, Any], str]


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    for name in ("HOME", "REAL_HOME"):
        monkeypatch.setenv(name, str(home))
    for name in ("AGY_PROFILE", "ANTIGRAVITY_PROFILE"):
        monkeypatch.delenv(name, raising=False)


def _load_module(name: str, path: Path) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def rer(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    for folder in (rs.KIT / "scripts", rs.DEV_SCRIPTS):
        monkeypatch.syspath_prepend(str(folder))
    return _load_module("run_external_review", rs.REVIEW_SCRIPT)


def _window(share: float, times: dict[str, str] | None = None) -> dict[str, Any]:
    return {"fraction": share, **(times or {})}


def _two_window_cases(
    cli: str,
    model_id: str | None,
    short: tuple[str, str],
    long: tuple[str, str],
    top: dict[str, str],
) -> list[Case]:
    """The short window empty, the long one empty, both empty, and an empty window without a time.

    `short` and `long` hold the label and the key of a window. `top` lies at the top level of each set.
    """
    (short_label, short_key), (long_label, long_key) = short, long

    def case(first: dict[str, Any], second: dict[str, Any], hint: str) -> Case:
        # `sharedPool` makes the Argon pool of Antigravity judge the 5-hour window too.
        quota = {short_key: first, long_key: {**second, "sharedPool": True}, **top}
        return cli, model_id, quota, hint

    return [
        case(
            _window(0.0, TIMED),
            _window(0.6, DATED),
            f", {short_label} {TIMED_TEXT}",
        ),
        case(
            _window(0.8, TIMED),
            _window(0.0, DATED),
            f", {long_label} {DATED_TEXT}",
        ),
        case(
            _window(0.0, TIMED),
            _window(0.0, DATED),
            f", {short_label} {TIMED_TEXT}, {long_label} {DATED_TEXT}",
        ),
        case(
            _window(0.8, TIMED),
            _window(0.0),
            f", {long_label} reset unknown",
        ),
        case(
            _window(0.0, COUNTED),
            _window(0.0),
            f", {short_label} {COUNTED_TEXT}, {long_label} reset unknown",
        ),
    ]


def _claude_and_codex_cases(cli: str) -> list[Case]:
    short, long = ("5H", "gemini5h"), ("7D", "geminiWeekly")

    def case(
        first: dict[str, Any], second: dict[str, Any], hint: str, **top: str
    ) -> Case:
        return cli, None, {"gemini5h": first, "geminiWeekly": second, **top}, hint

    return [
        *_two_window_cases(cli, None, short, long, {}),
        case(_window(0.0), _window(0.6, DATED), ", 5H reset unknown"),
        # The time at the top level stands in for the 5-hour window alone, and only without its own.
        case(_window(0.0), _window(0.6, DATED), f", 5H {TOP_TEXT}", **TOP),
        case(_window(0.0, COUNTED), _window(0.6), f", 5H {COUNTED_TEXT}", **TOP),
        case(_window(0.8, TIMED), _window(0.0), ", 7D reset unknown", **TOP),
        # A window that is unavailable blocks; a window without a share is judged as before.
        case(
            {"fraction": 1.0, "unavailable": True, **TIMED},
            _window(0.6, DATED),
            f", 5H {TIMED_TEXT}",
        ),
        case(dict(TIMED), dict(DATED), f", 5H {TIMED_TEXT}"),
    ]


def _agy_cases() -> list[Case]:
    """The three model pools; the time at the top level never stands in for one of their windows."""
    pools = (
        ("gemini-test-model", ("5H", "gemini5h"), ("7D", "geminiWeekly")),
        ("argon-test-model", ("5H", "gemini5h"), ("Argon", "argonWeekly")),
        (
            "claude-test-model",
            ("claude5h", "claude5h"),
            ("claudeWeekly", "claudeWeekly"),
        ),
    )
    cases: list[Case] = []
    for model_id, short, long in pools:
        cases.extend(_two_window_cases("agy", model_id, short, long, TOP))
        weekly = {**_window(0.6, DATED), "sharedPool": True}
        quota = {short[1]: _window(0.0), long[1]: weekly, **TOP}
        cases.append(("agy", model_id, quota, f", {short[0]} reset unknown"))
    return cases


def _kiro_cases() -> list[Case]:
    def case(key: str, window: dict[str, Any], hint: str, **top: str) -> Case:
        return "kiro", None, {key: window, **top}, hint

    def credits(share: float, number: float, times: dict[str, str]) -> dict[str, Any]:
        return {"fraction": share, "remaining": number, **times}

    return [
        case("creditsPool", credits(0.01, 100, TIMED), f", monthly {TIMED_TEXT}"),
        case("creditsPool", credits(0.5, 5, DATED), f", monthly {DATED_TEXT}"),
        case("creditsPool", credits(0.0, 0, COUNTED), f", monthly {COUNTED_TEXT}"),
        case("creditsPool", credits(0.0, 0, {}), ", monthly reset unknown"),
        case("creditsPool", credits(0.0, 0, {}), f", monthly {TOP_TEXT}", **TOP),
        case("gemini5h", credits(0.0, 0, TIMED), f", monthly {TIMED_TEXT}"),
    ]


def test_gmt_hp_03_an_exhausted_codex_account_names_the_reset_of_the_weekly_window(
    rer: Any,
) -> None:
    """[GMT-HP-03] [Tier C - Integration] an exhausted Codex account names the reset of the weekly window."""
    quota = {
        "status": "EXHAUSTED",
        "gemini5h": {"fraction": 1.0, "resetTimeLocal": "15:00"},
        "geminiWeekly": {
            "fraction": 0.0,
            "resetTimeLocal": "2026-12-27 06:00",
            "countdown": "1d 6h",
        },
    }

    assert rer.evaluate_provider_quota("codex", quota) == (
        False,
        "quota: 5H=100.0%, 7D=0.0%, status=EXHAUSTED, 7D resets=2026-12-27 06:00 (1d 6h)",
    )


def test_gmt_ec_03_each_provider_names_every_window_that_blocks_with_its_own_reset(
    rer: Any,
) -> None:
    """[GMT-EC-03] [Tier C - Integration] each provider names every window that blocks, with its own reset."""
    cases = [
        *_claude_and_codex_cases("claude"),
        *_claude_and_codex_cases("codex"),
        *_agy_cases(),
        *_kiro_cases(),
    ]

    for cli, model_id, quota, hint in cases:
        # A healthy status goes the way of the limits, `EXHAUSTED` the way of the status.
        for status in ("ACTIVE", "EXHAUSTED"):
            ok, detail = rer.evaluate_provider_quota(
                cli, {**quota, "status": status}, model_id=model_id
            )
            where = f"{cli} {model_id} {quota}: {detail}"
            assert ok is False, where
            assert detail.startswith("quota: "), where
            assert detail.endswith(hint), where
            assert "reset" not in detail[: -len(hint)], where


def test_gmt_ec_04_an_exhausted_account_without_an_empty_window_says_that_the_reset_is_unknown(
    rer: Any,
) -> None:
    """[GMT-EC-04] [Tier C - Integration] an exhausted account without an empty window says that the reset is unknown."""
    window = {"fraction": 0.8, "remaining": 800, **TIMED}
    keys = (
        "gemini5h",
        "geminiWeekly",
        "claude5h",
        "claudeWeekly",
        "argonWeekly",
        "creditsPool",
    )
    quota = {"status": "EXHAUSTED", **TOP, **{key: dict(window) for key in keys}}
    providers = (
        ("claude", None),
        ("codex", None),
        ("kiro", None),
        ("agy", "gemini-test-model"),
        ("agy", "argon-test-model"),
        ("agy", "claude-test-model"),
    )

    for cli, model_id in providers:
        ok, detail = rer.evaluate_provider_quota(cli, quota, model_id=model_id)
        assert ok is False, f"{cli} {model_id}: {detail}"
        assert detail.endswith(", reset unknown"), f"{cli} {model_id}: {detail}"
        assert "resets=" not in detail, f"{cli} {model_id}: {detail}"


def test_gmt_ar_02_exit_code_3_carries_the_reset_hints_to_the_reader(
    rer: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[GMT-AR-02] [Tier C - Integration] exit code 3 carries the reset hints to the reader."""
    repo = rs.review_repository(tmp_path)
    short = {"fraction": 1.0, "resetTimeLocal": "15:00"}
    weekly = {"fraction": 0.0, "resetTimeLocal": "2026-12-27 06:00"}
    quota = {
        "codex": {"status": "EXHAUSTED", "gemini5h": short, "geminiWeekly": weekly},
        "agy": {"status": "EXHAUSTED", "gemini5h": short, "argonWeekly": weekly},
    }
    pool = _load_module("agy_profile_pool", rs.KIT / "scripts" / "agy_profile_pool.py")
    hooks = {
        "_quota_fetcher_override": lambda cli, _profile=None: quota[cli],
        "_pool_override": pool,
        "_binary_resolver_override": lambda cli: f"/fake/bin/{cli}",
        "_launcher_override": lambda *_a, **_kw: pytest.fail("a reviewer started"),
    }
    for name, hook in hooks.items():
        monkeypatch.setattr(rer, name, hook)
    environment = rs.environment(tmp_path, PATH=str(rs.stub_bin(tmp_path, {})))
    monkeypatch.chdir(repo)
    errors = io.StringIO()

    with (
        mock.patch.dict(os.environ, environment, clear=True),
        contextlib.redirect_stderr(errors),
    ):
        code = rer.main(
            [
                "run",
                "--epic-dir",
                rs.EPIC,
                "--base",
                "main",
                "--auto-quota",
                "--provider-priority",
                "codex,agy",
            ]
        )

    assert code == 3, errors.getvalue()
    lines = errors.getvalue().splitlines()
    assert (
        "  - codex/default: SKIPPED (quota: 5H=100.0%, 7D=0.0%, status=EXHAUSTED,"
        " 7D resets=2026-12-27 06:00)"
    ) in lines, errors.getvalue()
    assert (
        "  - agy/default: SKIPPED (quota: status=EXHAUSTED, Argon resets=2026-12-27 06:00)"
    ) in lines, errors.getvalue()
