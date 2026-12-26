"""Task 06 of reviewer_isolation: a provider is ready only when it can finish.

Covers BDD Scenarios:
- RVI-HP-07: the catalogue offers the new Kiro model and the shipped presets do not use it
- RVI-EC-08: Kiro is ready only when it offers the bound model
- RVI-EC-09: Claude starts only with a login that outlasts the review
- RVI-ST-09: Kiro is asked for its models once per run
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Self

import pytest
import rvi_support

SCRIPTS = rvi_support.KIT / "scripts"
REVIEW_SCRIPTS = (
    rvi_support.KIT / "skills" / "dev-implementation" / "resources" / "scripts"
)
GUARD = rvi_support.KIT / "tests" / "host_guard"
ROLES = ("ai_architect_reviewer", "orchestrator", "programmer")
MODEL = "gpt-5.6-sol"
NOT_RENEWED = "login ends during the review and could not be renewed"
TIME_LIMIT = 1800


def _bind(home: Path, roles: tuple[str, ...]) -> None:
    """Write the personal configuration of `home` that binds each of `roles` to `kiro-sol` with the effort `high`."""
    folder = home / ".d3nexus"
    folder.mkdir(parents=True, exist_ok=True)
    overrides = {role: {"model": "kiro-sol", "effort": "high"} for role in roles}
    (folder / "personas.json").write_text(
        json.dumps({"schema_version": 1, "overrides": overrides}), encoding="utf-8"
    )


def _dev_config(
    repo: Path, env: dict[str, str], *args: str
) -> subprocess.CompletedProcess[str]:
    """Run `dev_config.py <args>` in `repo` with `env`."""
    return subprocess.run(
        [sys.executable, str(SCRIPTS / "dev_config.py"), *args],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def _resolve(repo: Path, env: dict[str, str]) -> dict[str, Any]:
    """The binding that `dev_config.py resolve ai_architect_reviewer --format json` prints."""
    proc = _dev_config(
        repo, env, "resolve", "ai_architect_reviewer", "--format", "json"
    )
    assert proc.returncode == 0, proc.stderr
    answer: dict[str, Any] = json.loads(proc.stdout)
    return answer


def _hermetic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point `HOME` and `REAL_HOME` of this process at a folder under `tmp_path`, make both scripts folders importable, and return the home."""
    home = Path(rvi_support.environment(tmp_path)["HOME"])
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    monkeypatch.syspath_prepend(str(SCRIPTS))
    monkeypatch.syspath_prepend(str(REVIEW_SCRIPTS))
    return home


def _quota(offered: list[str] | None) -> dict[str, Any]:
    """The quota data of Kiro with 500 credits and the list of offered models `offered`."""
    return {
        "success": True,
        "status": "ACTIVE",
        "isSessionActive": True,
        "creditsRemaining": 500,
        "creditsPool": {"fraction": 0.5, "remaining": 500.0, "limit": 1000.0},
        "offeredModels": offered,
    }


def _serving(quota: dict[str, Any]) -> Callable[[str], dict[str, Any]]:
    """A quota fetcher that answers every provider with `quota`."""
    return lambda _cli: quota


def test_rvi_hp_07_the_catalogue_offers_the_new_kiro_model_and_the_shipped_presets_do_not_use_it(
    tmp_path: Path,
) -> None:
    """[RVI-HP-07] [Tier C - Integration] the catalogue offers the new Kiro model and the shipped presets do not use it"""
    repo = rvi_support.repository(tmp_path)
    env = rvi_support.environment(tmp_path)

    without = _resolve(repo, env)
    _bind(Path(env["HOME"]), ("ai_architect_reviewer",))
    with_binding = _resolve(repo, env)

    assert without["cli"] == "agy"
    assert (with_binding["cli"], with_binding["model_id"]) == ("kiro", MODEL)
    assert with_binding["effort"] == "high"
    shipped = json.loads((SCRIPTS / "personas.default.json").read_text("utf-8"))
    assert shipped["models"]["kiro-sol"] == {
        "cli": "kiro",
        "id": MODEL,
        "efforts": ["low", "medium", "high", "xhigh"],
    }
    assert "kiro-sol" not in json.dumps(shipped["presets"])


def test_rvi_ec_08_kiro_is_ready_only_when_it_offers_the_bound_model(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[RVI-EC-08] [Tier C - Integration] Kiro is ready only when it offers the bound model"""
    home = _hermetic(tmp_path, monkeypatch)
    repo = rvi_support.repository(tmp_path)
    _bind(home, ("ai_architect_reviewer",))
    reply = tmp_path / "models-reply.json"
    rvi_support.stub(
        tmp_path / "bin",
        "kiro-cli",
        f'[ "$*" = "chat --list-models --format json" ] && [ -f "{reply}" ] && cat "{reply}"',
    )
    monkeypatch.setenv(
        "PATH",
        os.pathsep.join([str(GUARD), str(tmp_path / "bin"), "/usr/bin", "/bin"]),
    )
    import agy_quota
    import dev_config
    import run_external_review as rer

    monkeypatch.setattr(agy_quota, "REAL_HOME", str(home))
    # The data of the quota is a stand-in, but the list of models goes through `fetch_kiro_models` and the stand-in `kiro-cli`.
    monkeypatch.setattr(agy_quota, "fetch_kiro_quota", lambda: _quota(None))
    monkeypatch.setattr(rer, "_load_agy_quota", lambda: agy_quota)
    (home / ".kiro").mkdir()

    def models(*ids: str) -> str:
        return json.dumps({"models": [{"model_id": name} for name in ids]})

    # (what the stub answers, the list that Kiro gives, ready, the quota comes from the default fetcher)
    cases = [
        (models("claude-sonnet-5.5", MODEL), ["claude-sonnet-5.5", MODEL], True, False),
        (models("claude-sonnet-5.5"), ["claude-sonnet-5.5"], False, True),
        (None, None, True, False),
    ]
    for answer, offered, ready, by_default in cases:
        reply.unlink(missing_ok=True)
        if answer is not None:
            reply.write_text(answer, encoding="utf-8")
        assert agy_quota.fetch_kiro_models() == offered
        quota = _quota(offered)

        accepted, detail = rer.evaluate_provider_quota("kiro", quota, model_id=MODEL)
        code = dev_config.cmd_quota_check(
            repo,
            personas=["ai_architect_reviewer"],
            fetcher=None if by_default else _serving(quota),
            real_home=home,
        )
        output = capsys.readouterr().out

        assert accepted is ready, detail
        assert (code == 0) is ready, output
        if not ready:
            assert detail == f"model not offered: {MODEL}"
            assert f"model not offered: {MODEL}" in output

    # A list that cannot be read, or that is empty, never refuses.
    for text in ("not json", "[]", '{"models": []}', '{"models": "x"}', "{}"):
        reply.write_text(text, encoding="utf-8")
        assert agy_quota.fetch_kiro_models() is None, text
    (tmp_path / "bin" / "kiro-cli").unlink()
    assert agy_quota.fetch_kiro_models() is None


def test_rvi_ec_09_claude_starts_only_with_a_login_that_outlasts_the_review(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[RVI-EC-09] [Tier C - Integration] Claude starts only with a login that outlasts the review"""
    home = _hermetic(tmp_path, monkeypatch)
    repo = rvi_support.repository(tmp_path)
    keychain = home / "Library" / "Keychains" / "login.keychain-db"
    keychain.parent.mkdir(parents=True)
    keychain.write_text("not a keychain", encoding="utf-8")
    store, calls = tmp_path / "login.json", tmp_path / "security-calls.log"
    rvi_support.stub(
        tmp_path / "bin",
        "security",
        f'echo "$1" >> "{calls}"\n'
        'case "$1" in\n'
        f'  find-generic-password) [ -f "{store}" ] || exit 44; cat "{store}" ;;\n'
        "  add-generic-password) while [ $# -gt 0 ]; do\n"
        f'    if [ "$1" = "-w" ]; then printf %s "$2" > "{store}"; break; fi; shift\n'
        "  done ;;\n"
        "  *) exit 1 ;;\n"
        "esac",
    )
    # The review runner has no launcher here, so a Claude that it starts by mistake is this stand-in.
    started = tmp_path / "claude-started.log"
    rvi_support.stub(tmp_path / "bin", "claude", f'echo started >> "{started}"; exit 1')
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    import agy_quota
    import run_external_review as rer

    monkeypatch.setattr(agy_quota, "REAL_HOME", str(home))
    monkeypatch.setattr(rer, "_launcher_override", None)

    renewals: list[object] = []
    refused = {"on": False}

    class _Reply:
        status = 200

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *_exc: object) -> None:
            return None

        def read(self) -> bytes:
            return json.dumps(
                {
                    "access_token": "invented-renewed-access",
                    "refresh_token": "invented-renewed-refresh",
                    "expires_in": 28800,
                }
            ).encode()

    def renew(request: object, timeout: float | None = None) -> _Reply:
        renewals.append(request)
        if refused["on"]:
            raise OSError("renewal refused")
        return _Reply()

    monkeypatch.setattr(agy_quota.urllib.request, "urlopen", renew)

    def store_login(minutes: float | None) -> None:
        store.unlink(missing_ok=True)
        if minutes is not None:
            ends = int((time.time() + minutes * 60) * 1000)
            store.write_text(
                json.dumps(
                    {
                        "claudeAiOauth": {
                            "accessToken": "invented-old-access",
                            "refreshToken": "invented-old-refresh",
                            "expiresAt": ends,
                        }
                    }
                ),
                encoding="utf-8",
            )

    def stored_access() -> str | None:
        if not store.is_file():
            return None
        doc = json.loads(store.read_text(encoding="utf-8"))
        return str(doc["claudeAiOauth"]["accessToken"])

    def candidates() -> argparse.Namespace:
        monkeypatch.setattr(
            rer, "_binary_resolver_override", lambda _cli: "/stub/claude"
        )
        monkeypatch.setattr(
            rer,
            "_quota_fetcher_override",
            lambda _cli, _profile=None: {
                "status": "ACTIVE",
                "gemini5h": {"fraction": 0.9},
                "geminiWeekly": {"fraction": 0.9},
            },
        )
        args = argparse.Namespace(
            epic_dir=None,
            auto_quota=False,
            cli="claude",
            profile=None,
            timeout=TIME_LIMIT,
            _resolved_candidates=([("claude", "opus", "high")], {}),
        )
        return args

    def preflight() -> tuple[bool, list[str], bool]:
        return rer._preflight_has_eligible_candidate(
            root=repo, args=candidates(), kind="epic", real_home=home, quota_cache={}
        )

    def walk() -> int:
        return rer._run_with_candidate_exhaustion(
            root=repo,
            args=candidates(),
            sha=rvi_support.git(repo, "rev-parse", "HEAD"),
            kind="epic",
            target_slug="demo",
            build_prompt=lambda _provider, _model: "prompt",
        )

    # (minutes until the login ends, the renewal is refused, answer, access token kept, renewals)
    cases: list[tuple[float | None, bool, bool, str | None, int]] = [
        (120, False, True, "invented-old-access", 0),
        (10, False, True, "invented-renewed-access", 1),
        (10, True, False, "invented-old-access", 1),
        (None, False, True, None, 0),
    ]
    for minutes, refuse, expected, kept, attempts in cases:
        store_login(minutes)
        refused["on"] = refuse
        renewals.clear()

        assert agy_quota.claude_login_outlasts(TIME_LIMIT) is expected, (
            minutes,
            refuse,
        )

        assert stored_access() == kept, (minutes, refuse)
        assert len(renewals) == attempts, (minutes, refuse)
        if kept == "invented-renewed-access":
            doc = json.loads(store.read_text(encoding="utf-8"))
            assert doc["claudeAiOauth"]["expiresAt"] > (time.time() + TIME_LIMIT) * 1000
        reason = rer._start_problem("claude", TIME_LIMIT)
        ready, ledger, _flag = preflight()
        if expected:
            assert reason is None, (minutes, refuse)
            assert ready is True and ledger == []
        else:
            assert reason == NOT_RENEWED
            assert ready is False
            assert ledger == [f"claude/default: SKIPPED ({NOT_RENEWED})"]

    # The walk over the candidates skips Claude too, and starts nothing.
    store_login(10)
    refused["on"] = True
    capsys.readouterr()
    assert walk() == rer.EXIT_CANDIDATES_EXHAUSTED
    assert f"claude/default: SKIPPED ({NOT_RENEWED})" in capsys.readouterr().err
    assert not started.exists()

    # A launcher that a test puts in place, and another provider, are never judged by the login.
    assert rer._start_problem("codex", TIME_LIMIT) is None
    monkeypatch.setattr(rer, "_launcher_override", lambda *_a, **_k: (0, "", ""))
    assert rer._start_problem("claude", TIME_LIMIT) is None
    monkeypatch.setattr(rer, "_launcher_override", None)

    # A home without a login keychain is never asked.
    keychain.unlink()
    calls.write_text("", encoding="utf-8")
    assert agy_quota.claude_login_outlasts(TIME_LIMIT) is True
    assert rer._start_problem("claude", TIME_LIMIT) is None
    assert calls.read_text(encoding="utf-8") == ""


def test_rvi_st_09_kiro_is_asked_for_its_models_once_per_run(tmp_path: Path) -> None:
    """[RVI-ST-09] [Tier C - Integration] Kiro is asked for its models once per run"""
    repo = rvi_support.repository(tmp_path)
    env = rvi_support.environment(tmp_path)
    home = Path(env["HOME"])
    (home / ".kiro").mkdir()
    counter = tmp_path / "list-models.count"
    rvi_support.stub(
        home / ".local" / "bin",
        "kiro-cli",
        'case "$1" in\n'
        "  whoami) echo 'Logged in with Builder ID'; echo 'Email: kiro@example.invalid' ;;\n"
        '  chat) case " $* " in\n'
        f'    *" --list-models "*) echo x >> "{counter}"; '
        f"""echo '{{"models": [{{"model_id": "{MODEL}"}}]}}' ;;\n"""
        "    *) exit 1 ;;\n"
        "  esac ;;\n"
        "  *) exit 1 ;;\n"
        "esac",
    )
    env["PATH"] = os.pathsep.join(
        [str(GUARD), str(home / ".local" / "bin"), "/usr/bin", "/bin"]
    )
    _bind(home, ROLES)

    proc = _dev_config(repo, env, "quota-check")

    assert proc.returncode in (0, 2), proc.stderr
    for role in ROLES:
        assert any(
            line.startswith(f"{role} (kiro/kiro-sol)")
            for line in proc.stdout.splitlines()
        ), proc.stdout
    calls = counter.read_text(encoding="utf-8").splitlines() if counter.exists() else []
    assert len(calls) == 1


def _claude_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, security: str
) -> tuple[Any, Path]:
    """`agy_quota` for a home under `tmp_path` where `security` is the stand-in `security` (shell body); returns both."""
    home = _hermetic(tmp_path, monkeypatch)
    rvi_support.stub(tmp_path / "bin", "security", security)
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    import agy_quota

    monkeypatch.setattr(agy_quota, "REAL_HOME", str(home))
    return agy_quota, home


def _claude_login(access: str, refresh: str, minutes: float | None) -> str:
    """The JSON of a stored Claude login with invented values that ends in `minutes` (never, for `None`)."""
    login: dict[str, object] = {"accessToken": access, "refreshToken": refresh}
    if minutes is not None:
        login["expiresAt"] = int((time.time() + minutes * 60) * 1000)
    return json.dumps({"claudeAiOauth": login})


def test_a_renewed_login_that_could_not_be_stored_is_not_answered_as_a_login(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The renewal gives out a new refresh token, so a login that was not stored is lost: no further renewal, no token."""
    stores = {"host": tmp_path / "host.json", "profile": tmp_path / "profile.json"}
    agy_quota, home = _claude_home(
        tmp_path,
        monkeypatch,
        'case "$1" in\n'
        "  find-generic-password) for last; do :; done\n"
        f'    case "$last" in *antigravity_homes*) file="{stores["profile"]}" ;; *) file="{stores["host"]}" ;; esac\n'
        '    [ -f "$file" ] || exit 44; cat "$file" ;;\n'
        "  *) exit 1 ;;\n"
        "esac",
    )
    profile = home / "antigravity_homes" / "profile-1"
    for keychain in (
        home / "Library" / "Keychains" / "login.keychain-db",
        profile / "Library" / "Keychains" / "profile-1.keychain-db",
    ):
        keychain.parent.mkdir(parents=True)
        keychain.write_text("not a keychain", encoding="utf-8")
    monkeypatch.setenv("HOME", str(profile))
    stores["host"].write_text(
        _claude_login("invented-host-access", "invented-host-refresh", 10),
        encoding="utf-8",
    )
    stores["profile"].write_text(
        _claude_login("invented-profile-access", "invented-profile-refresh", 12),
        encoding="utf-8",
    )
    renewals: list[object] = []

    class _Reply:
        status = 200

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *_exc: object) -> None:
            return None

        def read(self) -> bytes:
            return json.dumps(
                {"access_token": "invented-renewed-access", "expires_in": 28800}
            ).encode()

    def renew(request: object, timeout: float | None = None) -> _Reply:
        renewals.append(request)
        return _Reply()

    monkeypatch.setattr(agy_quota.urllib.request, "urlopen", renew)

    assert agy_quota.get_claude_oauth_token(min_valid_seconds=TIME_LIMIT) == (
        None,
        None,
        False,
    )
    assert len(renewals) == 1
    assert agy_quota.claude_login_outlasts(TIME_LIMIT) is False


def _login_stores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, refuse: bool
) -> tuple[Any, dict[str, Path], list[object]]:
    """`agy_quota` for a home with a host and an own-profile login keychain whose logins are the files of the returned stores.

    The renewal is refused when `refuse`, else it succeeds and the host store takes the renewed login; every try is in the list.
    """
    stores = {"host": tmp_path / "host.json", "profile": tmp_path / "profile.json"}
    agy_quota, home = _claude_home(
        tmp_path,
        monkeypatch,
        'case "$1" in\n'
        "  find-generic-password) for last; do :; done\n"
        f'    case "$last" in *antigravity_homes*) file="{stores["profile"]}" ;; *) file="{stores["host"]}" ;; esac\n'
        '    [ -f "$file" ] || exit 44; cat "$file" ;;\n'
        "  add-generic-password) while [ $# -gt 0 ]; do\n"
        f'    if [ "$1" = "-w" ]; then printf %s "$2" > "{stores["host"]}"; break; fi; shift\n'
        "  done ;;\n"
        "  *) exit 1 ;;\n"
        "esac",
    )
    profile = home / "antigravity_homes" / "profile-1"
    for keychain in (
        home / "Library" / "Keychains" / "login.keychain-db",
        profile / "Library" / "Keychains" / "profile-1.keychain-db",
    ):
        keychain.parent.mkdir(parents=True)
        keychain.write_text("not a keychain", encoding="utf-8")
    monkeypatch.setenv("HOME", str(profile))
    renewals: list[object] = []

    class _Reply:
        status = 200

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *_exc: object) -> None:
            return None

        def read(self) -> bytes:
            return json.dumps(
                {"access_token": "invented-renewed-access", "expires_in": 28800}
            ).encode()

    def renew(request: object, timeout: float | None = None) -> _Reply:
        renewals.append(request)
        if refuse:
            raise OSError("renewal refused")
        return _Reply()

    monkeypatch.setattr(agy_quota.urllib.request, "urlopen", renew)
    return agy_quota, stores, renewals


@pytest.mark.parametrize("minutes", [-10, 0.5], ids=["ended", "ends-in-30-seconds"])
@pytest.mark.parametrize("where", ["host", "profile"])
def test_a_stored_login_that_ended_and_cannot_be_renewed_is_not_answered_as_absent(
    where: str, minutes: float, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A login that is stored in the host or the own-profile keychain is not an absent one: the answer is False, after one renewal."""
    agy_quota, stores, renewals = _login_stores(tmp_path, monkeypatch, refuse=True)
    stores[where].write_text(
        _claude_login("invented-old-access", "invented-old-refresh", minutes),
        encoding="utf-8",
    )
    import run_external_review as rer

    monkeypatch.setattr(rer, "_launcher_override", None)

    assert agy_quota.claude_login_outlasts(TIME_LIMIT) is False
    assert len(renewals) == 1
    assert rer._start_problem("claude", TIME_LIMIT) == NOT_RENEWED


def test_a_login_that_ended_and_can_be_renewed_is_stored_and_answered_as_a_login(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The renewal runs once, the host keychain keeps the renewed login, and the answer is True."""
    agy_quota, stores, renewals = _login_stores(tmp_path, monkeypatch, refuse=False)
    stores["host"].write_text(
        _claude_login("invented-old-access", "invented-old-refresh", -10),
        encoding="utf-8",
    )

    assert agy_quota.claude_login_outlasts(TIME_LIMIT) is True

    assert len(renewals) == 1
    kept = json.loads(stores["host"].read_text(encoding="utf-8"))["claudeAiOauth"]
    assert kept["accessToken"] == "invented-renewed-access"


def test_a_login_that_ended_and_is_only_in_the_plain_text_file_is_answered_as_not_renewed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The credentials file is stored, though the renewal never reads it: the answer is False, without a renewal."""
    agy_quota, _stores, renewals = _login_stores(tmp_path, monkeypatch, refuse=False)
    plain = Path(agy_quota.REAL_HOME) / ".claude" / ".credentials.json"
    plain.parent.mkdir(parents=True)
    plain.write_text(
        _claude_login("invented-plain-access", "invented-plain-refresh", -10),
        encoding="utf-8",
    )

    assert agy_quota.claude_login_outlasts(TIME_LIMIT) is False
    assert renewals == []


@pytest.mark.parametrize(
    "record",
    [
        {},
        {"expiresAt": 1},
        {"accessToken": " ", "refreshToken": ""},
        {"accessToken": None, "refreshToken": None, "expiresAt": 1},
    ],
    ids=["empty", "end-only", "blank-tokens", "null-tokens"],
)
def test_a_login_record_without_a_token_is_answered_as_absent(
    record: dict[str, object], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A record with neither an access token nor a refresh token holds no login: the answer is True, without a renewal."""
    agy_quota, stores, renewals = _login_stores(tmp_path, monkeypatch, refuse=True)
    stores["host"].write_text(json.dumps({"claudeAiOauth": record}), encoding="utf-8")

    assert agy_quota.claude_login_outlasts(TIME_LIMIT) is True
    assert renewals == []


@pytest.mark.parametrize(
    ("minutes", "needed", "kept"),
    [
        (-1, 60, False),
        (10, 60, True),
        (10, TIME_LIMIT, False),
        (120, TIME_LIMIT, True),
        (None, TIME_LIMIT, True),
    ],
    ids=[
        "ended",
        "ends-later-than-needed",
        "ends-sooner-than-needed",
        "long-lived",
        "no-end",
    ],
)
def test_a_login_in_plain_text_is_judged_by_its_end_like_a_stored_one(
    minutes: float | None,
    needed: int,
    kept: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The credentials file is accepted only when its login ends later than `needed` seconds from now."""
    agy_quota, home = _claude_home(tmp_path, monkeypatch, "exit 44")
    plain = home / ".claude" / ".credentials.json"
    plain.parent.mkdir(parents=True)
    plain.write_text(
        _claude_login("invented-plain-access", "invented-plain-refresh", minutes),
        encoding="utf-8",
    )

    token, _email, logged_in = agy_quota.get_claude_oauth_token(
        min_valid_seconds=needed
    )

    assert (token, logged_in) == (
        ("invented-plain-access", True) if kept else (None, False)
    )


def _login_keychain(home: Path) -> None:
    """Make the host login keychain file of `home`; its content is not read, `security` is a stand-in."""
    keychain = home / "Library" / "Keychains" / "login.keychain-db"
    keychain.parent.mkdir(parents=True, exist_ok=True)
    keychain.write_text("not a keychain", encoding="utf-8")


@pytest.mark.parametrize(
    "after",
    ["exec /bin/sleep 30", "exit 36", "echo 'this is not json'"],
    ids=["time-limit", "exit-code-36", "not-json"],
)
def test_a_login_that_cannot_be_read_after_a_refused_renewal_is_not_answered_as_absent(
    after: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first read finds the login that ended, the renewal is refused, and the read after it fails: the answer is False, not "no login"."""
    tried, store = tmp_path / "renewal-tried", tmp_path / "host.json"
    agy_quota, home = _claude_home(
        tmp_path,
        monkeypatch,
        f'if [ -f "{tried}" ]; then {after}; fi\n'
        'case "$1" in\n'
        f'  find-generic-password) [ -f "{store}" ] || exit 44; cat "{store}" ;;\n'
        "  *) exit 1 ;;\n"
        "esac",
    )
    _login_keychain(home)
    store.write_text(
        _claude_login("invented-old-access", "invented-old-refresh", -10),
        encoding="utf-8",
    )
    renewals: list[object] = []

    def refuse(request: object, timeout: float | None = None) -> None:
        renewals.append(request)
        tried.write_text("tried", encoding="utf-8")
        raise OSError("renewal refused")

    monkeypatch.setattr(agy_quota.urllib.request, "urlopen", refuse)

    assert agy_quota.claude_login_outlasts(TIME_LIMIT) is False
    assert len(renewals) == 1


def test_a_credentials_file_that_is_not_json_is_not_answered_as_absent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The keychains certainly hold no login, but the plain text file exists and cannot be read: the answer is False."""
    agy_quota, home = _claude_home(tmp_path, monkeypatch, "exit 44")
    _login_keychain(home)
    plain = home / ".claude" / ".credentials.json"
    plain.parent.mkdir(parents=True)
    plain.write_text("this is not json", encoding="utf-8")

    assert agy_quota.claude_login_outlasts(TIME_LIMIT) is False


@pytest.mark.parametrize("where", ["host", "profile"])
def test_a_record_that_holds_only_other_data_is_answered_as_absent(
    where: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Claude keeps other data in the same item: a record without `claudeAiOauth` holds no login, and the answer is True."""
    agy_quota, stores, renewals = _login_stores(tmp_path, monkeypatch, refuse=True)
    stores[where].write_text(json.dumps({"mcpOAuth": {}}), encoding="utf-8")

    assert agy_quota.claude_login_outlasts(TIME_LIMIT) is True
    assert renewals == []
