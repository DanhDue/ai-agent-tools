"""Integration tests for the quota dashboard state that lives outside the repository.

Covers BDD scenarios:
- AEH-HP-03
- AEH-EC-03
- AEH-ST-03
- AEH-AR-03
- AEH-FR-03
"""

from __future__ import annotations

from dataclasses import dataclass
import importlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
CHECK_TASKS_DIR = REPO_ROOT / "skills" / "check-tasks" / "resources" / "scripts"
REFRESH_SESSION_DIR = REPO_ROOT / "skills" / "refresh-session" / "resources" / "scripts"
TEMPLATE = (
    REPO_ROOT
    / "skills"
    / "check-quota"
    / "resources"
    / "dashboard"
    / "quota_dashboard.html"
)
CHECK_QUOTA_SKILL = REPO_ROOT / "skills" / "check-quota" / "SKILL.md"
CROSS_MODEL_REVIEW_SKILL = REPO_ROOT / "skills" / "cross-model-review" / "SKILL.md"
EMPTY_DATA_LINE = "const PROFILES_DATA = {};"
STATE_REL = Path(".d3nexus") / "quota_dashboard"
PLUGIN_COPY_REL = (
    Path(".gemini")
    / "config"
    / "plugins"
    / "d3nexus"
    / "skills"
    / "check-quota"
    / "resources"
    / "dashboard"
    / "quota_dashboard.html"
)
ADDRESS = "user@example.com"
ADDRESS_TOKEN = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+")


@dataclass
class QuotaEnv:
    """The temporary home, the imported quota module and the commands that the test recorded."""

    home: Path
    quota: Any
    commands: list[list[str]]


def _make_env(home: Path, monkeypatch: pytest.MonkeyPatch) -> QuotaEnv:
    """Point every home variable at `home` and cut the module off from providers and the pool."""
    home.mkdir()
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("D3NEXUS_QUOTA_STATE_DIR", raising=False)
    monkeypatch.syspath_prepend(str(SCRIPTS_DIR))
    commands: list[list[str]] = []

    def fake_run(cmd: list[str], *args: Any, **kwargs: Any) -> Any:
        del args, kwargs
        commands.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    quota = importlib.import_module("agy_quota")
    monkeypatch.setattr(quota, "REAL_HOME", str(home))
    monkeypatch.setattr(quota, "CACHED_PROFILES_DATA", {})
    monkeypatch.setattr(quota, "CACHED_HTML_MTIME", 0.0)
    monkeypatch.setattr(quota, "fetch_claude_quota", lambda *a, **k: {})
    monkeypatch.setattr(quota, "fetch_codex_quota", lambda *a, **k: {})
    monkeypatch.setattr(quota, "fetch_kiro_quota", lambda *a, **k: {})
    monkeypatch.setattr(quota, "is_valid_antigravity_profile", lambda *a, **k: True)
    monkeypatch.setattr(quota, "_sync_pool_quota_cache", lambda *a, **k: None)
    return QuotaEnv(home=home, quota=quota, commands=commands)


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> QuotaEnv:
    """A temporary home for one test."""
    return _make_env(tmp_path / "home", monkeypatch)


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def _import_check_tasks(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.syspath_prepend(str(CHECK_TASKS_DIR))
    return importlib.import_module("tasks_server")


def _import_refresh_session(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.syspath_prepend(str(REFRESH_SESSION_DIR))
    return importlib.import_module("refresh_session")


def _data_block(page: str) -> str:
    """Return the text after `const PROFILES_DATA = ` up to the first line that is ';' or ends with '};'."""
    start = page.index("const PROFILES_DATA = ") + len("const PROFILES_DATA = ")
    kept: list[str] = []
    for line in page[start:].split("\n"):
        kept.append(line)
        if line == ";" or line.endswith("};"):
            break
    return "\n".join(kept).rstrip().removesuffix(";")


def test_aeh_hp_03_cache_update_writes_state_under_home_and_leaves_template(
    env: QuotaEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[AEH-HP-03] A cache update writes the cache and the rendered page under the home folder and leaves the template alone."""
    state = env.home / STATE_REL
    assert env.quota.get_dashboard_html_path() == state / "quota_dashboard.html"
    assert not state.exists()
    plugin_copy = env.home / PLUGIN_COPY_REL
    plugin_copy.parent.mkdir(parents=True)
    plugin_copy.write_text("untouched", encoding="utf-8")
    template_before = TEMPLATE.read_bytes()

    env.quota.update_cached_profile("prof_a", {"email": ADDRESS, "status": "ACTIVE"})

    cache = state / "profiles.json"
    page = state / "quota_dashboard.html"
    assert json.loads(cache.read_text(encoding="utf-8"))["prof_a"]["email"] == ADDRESS
    assert ADDRESS in page.read_text(encoding="utf-8")
    assert _mode(cache) == 0o600
    assert _mode(page) == 0o600
    assert _mode(state) == 0o700
    assert TEMPLATE.read_bytes() == template_before
    assert plugin_copy.read_text(encoding="utf-8") == "untouched"
    assert not [c for c in env.commands if Path(str(c[0])).name in ("security", "agy")]

    model_discovery = importlib.import_module("model_discovery")
    assert model_discovery.read_cached_quota_profiles()["prof_a"]["email"] == ADDRESS
    tasks_server = _import_check_tasks(monkeypatch)
    assert tasks_server._load_cached_quota_profiles_map()["prof_a"]["email"] == ADDRESS
    refresh_session = _import_refresh_session(monkeypatch)
    monkeypatch.setattr(refresh_session, "REAL_HOME_DIR", env.home)
    assert refresh_session._default_dashboard_html_candidates() == [page]
    assert refresh_session._get_cached_profile_argon_mode("prof_a") == "none"


def test_aeh_ec_03_state_dir_override_and_markup_like_data_render_unchanged(
    env: QuotaEnv, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[AEH-EC-03] The state folder follows the override variable, and data that looks like markup or like a pattern is rendered unchanged."""
    outside = tmp_path / "outside" / "state"
    monkeypatch.setenv("D3NEXUS_QUOTA_STATE_DIR", str(outside))
    note = "</script>" + "\\" + "g<1>" + "\\" + "1" + "$" + "1"
    entry = {"note": note}
    assert env.quota.get_dashboard_html_path() == outside / "quota_dashboard.html"

    env.quota.update_cached_profile("prof_a", entry)

    assert (outside / "profiles.json").is_file()
    assert (outside / "quota_dashboard.html").is_file()
    assert not (env.home / STATE_REL).exists()
    page = (outside / "quota_dashboard.html").read_text(encoding="utf-8")
    template = TEMPLATE.read_text(encoding="utf-8")
    assert page.count("</script>") == template.count("</script>")
    parsed = json.loads(_data_block(page))
    assert parsed["prof_a"] == entry


def test_aeh_st_03_served_page_follows_template_and_cache_without_rendered_file(
    env: QuotaEnv, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[AEH-ST-03] The served page follows the template and the cache without a rendered file."""
    state = env.home / STATE_REL
    assert env.quota.get_dashboard_html_path() == state / "quota_dashboard.html"
    env.quota.update_cached_profile("prof_a", {"email": ADDRESS})
    (state / "quota_dashboard.html").unlink()
    template = TEMPLATE.read_text(encoding="utf-8")
    assert template.count("</body>") == 1
    template_v2 = tmp_path / "template_v2.html"
    template_v2.write_text(
        template.replace("</body>", "<!-- v2 -->\n</body>"), encoding="utf-8"
    )
    monkeypatch.setattr(env.quota, "dashboard_template_path", lambda: template_v2)
    monkeypatch.setattr(env.quota, "CACHED_PROFILES_DATA", {})
    monkeypatch.setattr(env.quota, "CACHED_HTML_MTIME", 0.0)
    cache_mtime = (state / "profiles.json").stat().st_mtime_ns

    result = env.quota.render_dashboard_html(env.quota.load_cached_profiles())

    assert "<!-- v2 -->" in result
    assert ADDRESS in result
    assert (state / "profiles.json").stat().st_mtime_ns == cache_mtime
    assert not (state / "quota_dashboard.html").exists()


def test_aeh_ar_03_tracked_page_empty_template_exemption_gone_skill_embeds_home_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[AEH-AR-03] The tracked page is an empty template, the clean-tree exemption is gone and the skill embeds the page in the home folder."""
    page = TEMPLATE.read_text(encoding="utf-8")
    assert [line.strip() for line in page.split("\n")].count(EMPTY_DATA_LINE) == 1
    assert page.count(EMPTY_DATA_LINE) == 1
    assert not ADDRESS_TOKEN.findall(page)

    monkeypatch.syspath_prepend(str(SCRIPTS_DIR))
    bookkeeping = importlib.import_module("_bookkeeping_paths")
    assert bookkeeping.ALWAYS_EXEMPT == (".devtool/state",)

    quota_text = (SCRIPTS_DIR / "agy_quota.py").read_text(encoding="utf-8")
    assert "sync_copies" not in quota_text
    assert "antigravity/brain" not in quota_text

    skill = CHECK_QUOTA_SKILL.read_text(encoding="utf-8")
    assert ".d3nexus/quota_dashboard/quota_dashboard.html" in skill
    assert "--render-dashboard" in skill
    assert "<skill_dir>/resources/dashboard/quota_dashboard.html" not in skill
    assert "file://~" not in skill
    assert "quota_dashboard.html" not in CROSS_MODEL_REVIEW_SKILL.read_text(
        encoding="utf-8"
    )


def test_aeh_fr_03_broken_template_broken_cache_unwritable_folder_reported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[AEH-FR-03] A broken template, a broken cache and an unwritable state folder are reported and never touch the tracked page."""
    template_before = TEMPLATE.read_bytes()
    template = TEMPLATE.read_text(encoding="utf-8")

    with monkeypatch.context() as case:
        env1 = _make_env(tmp_path / "home1", case)
        lines = template.split("\n")
        kept = [line for line in lines if line.strip() != EMPTY_DATA_LINE]
        assert len(kept) == len(lines) - 1
        broken = tmp_path / "broken_template.html"
        broken.write_text("\n".join(kept), encoding="utf-8")
        case.setattr(env1.quota, "dashboard_template_path", lambda: broken)
        with pytest.raises(RuntimeError) as raised:
            env1.quota.render_dashboard_html({})
        assert "PROFILES_DATA" in str(raised.value)
        assert str(broken) in str(raised.value)

    with monkeypatch.context() as case:
        env2 = _make_env(tmp_path / "home2", case)
        state2 = env2.home / STATE_REL
        state2.mkdir(parents=True)
        (state2 / "profiles.json").write_text("{not json", encoding="utf-8")
        loaded = env2.quota.load_cached_profiles()
        assert isinstance(loaded, dict)
        assert "prof_a" not in loaded

    with monkeypatch.context() as case:
        env3 = _make_env(tmp_path / "home3", case)
        state3 = env3.home / STATE_REL
        assert env3.quota.get_dashboard_html_path() == state3 / "quota_dashboard.html"
        state3.mkdir(parents=True)
        capsys.readouterr()
        state3.chmod(0o500)
        try:
            assert (
                env3.quota.update_cached_profile("prof_a", {"email": ADDRESS}) is None
            )
        finally:
            state3.chmod(0o700)
        err_lines = capsys.readouterr().err.splitlines()
        assert any(
            line.startswith("warning: quota dashboard state not written")
            for line in err_lines
        )

    assert TEMPLATE.read_bytes() == template_before


def test_dashboard_state_never_raises_and_names_the_failed_stage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The state write names the stage that failed on stderr and never raises, whatever the template or the data."""
    template_before = TEMPLATE.read_bytes()
    not_utf8 = tmp_path / "not_utf8.html"
    not_utf8.write_bytes(b"\xff" + template_before)
    missing = tmp_path / "missing.html"
    profiles = {"prof_a": {"email": ADDRESS}}

    for name, template_path in (("home_a", not_utf8), ("home_b", missing)):
        with monkeypatch.context() as case:
            env = _make_env(tmp_path / name, case)
            case.setattr(
                env.quota, "dashboard_template_path", lambda t=template_path: t
            )
            capsys.readouterr()
            assert env.quota._write_dashboard_state(profiles) is None
            state = env.home / STATE_REL
            err_lines = capsys.readouterr().err.splitlines()
            assert json.loads((state / "profiles.json").read_text("utf-8")) == profiles
            assert any(
                line.startswith("warning: quota dashboard page not rendered")
                for line in err_lines
            ), err_lines
            assert not (state / "quota_dashboard.html").exists()

    unwritable = {
        "home_c": {"prof_a": {"when": object()}},
        "home_d": {"prof_a": {"note": "\ud800"}},
    }
    for name, data in unwritable.items():
        with monkeypatch.context() as case:
            env = _make_env(tmp_path / name, case)
            capsys.readouterr()
            assert env.quota._write_dashboard_state(data) is None
            err_lines = capsys.readouterr().err.splitlines()
            assert any(
                line.startswith("warning: quota dashboard state not written")
                for line in err_lines
            ), err_lines
            assert not (env.home / STATE_REL / "profiles.json").exists()

    assert TEMPLATE.read_bytes() == template_before


def _recording_page_handler(quota: Any) -> tuple[Any, list[tuple[Any, ...]]]:
    """A handler for `GET /` that records what it would send instead of writing to a socket."""
    calls: list[tuple[Any, ...]] = []
    handler = quota.QuotaDashboardHandler.__new__(quota.QuotaDashboardHandler)
    handler.path = "/"
    handler.wfile = io.BytesIO()
    handler.send_error = lambda *a: calls.append(("send_error", *a))
    handler.send_response = lambda *a: calls.append(("send_response", *a))
    handler.send_header = lambda *a: calls.append(("send_header", *a))
    handler.end_headers = lambda: calls.append(("end_headers",))
    handler._maybe_trigger_hot_reload = lambda: None
    return handler, calls


def test_page_route_answers_404_for_a_missing_broken_or_undecodable_template(
    env: QuotaEnv, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The page route answers 404 once, and sends no page, for a template that is missing, has no data line or is not UTF-8."""
    no_data_line = tmp_path / "no_data_line.html"
    no_data_line.write_text("<html></html>\n", encoding="utf-8")
    not_utf8 = tmp_path / "not_utf8.html"
    not_utf8.write_bytes(b"\xff" + TEMPLATE.read_bytes())
    missing = tmp_path / "missing.html"

    for template_path in (missing, no_data_line, not_utf8):
        monkeypatch.setattr(
            env.quota, "dashboard_template_path", lambda t=template_path: t
        )
        handler, calls = _recording_page_handler(env.quota)

        handler.do_GET()

        assert calls == [("send_error", 404, "Dashboard HTML not found")], template_path
        assert handler.wfile.getvalue() == b""


def test_rendered_data_block_holds_no_angle_bracket(env: QuotaEnv) -> None:
    """Data that opens a comment and a script reaches the page without a single < in the data block."""
    entry = {"note": "<!--" + "<script>" + "x"}

    env.quota.update_cached_profile("prof_a", entry)

    page = (env.home / STATE_REL / "quota_dashboard.html").read_text(encoding="utf-8")
    block = _data_block(page)
    assert "<" not in block
    assert json.loads(block)["prof_a"] == entry
    assert page.count("</script>") == TEMPLATE.read_text(encoding="utf-8").count(
        "</script>"
    )


def test_render_dashboard_target_writes_state_and_prints_the_path(
    env: QuotaEnv,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """--render-dashboard writes the page from the cache and prints its path; --static also opens it."""
    state = env.home / STATE_REL
    state.mkdir(parents=True)
    (state / "profiles.json").write_text(
        json.dumps({"prof_a": {"email": ADDRESS}}), encoding="utf-8"
    )
    page = state / "quota_dashboard.html"

    monkeypatch.setattr(sys, "argv", ["agy_quota.py", "--render-dashboard"])
    env.quota.main()

    out_lines = capsys.readouterr().out.splitlines()
    assert out_lines == [os.path.abspath(env.quota.get_dashboard_html_path())]
    assert ADDRESS in page.read_text(encoding="utf-8")
    assert env.commands == []

    page.unlink()
    monkeypatch.setattr(sys, "argv", ["agy_quota.py", "--ui", "--static"])
    env.quota.main()

    assert env.commands == [["open", str(page)]]
    assert ADDRESS in page.read_text(encoding="utf-8")


def test_existing_state_folder_keeps_its_mode(env: QuotaEnv) -> None:
    """A state folder that already exists keeps its mode; the two files in it are private."""
    state = env.home / STATE_REL
    state.mkdir(parents=True)
    state.chmod(0o755)

    env.quota.update_cached_profile("prof_a", {"email": ADDRESS})

    assert _mode(state) == 0o755
    assert _mode(state / "profiles.json") == 0o600
    assert _mode(state / "quota_dashboard.html") == 0o600


def _seed_page(state: Path, profiles: dict[str, Any]) -> Path:
    """Write the template with `profiles` in its data line into the state folder `state`."""
    state.mkdir(parents=True, exist_ok=True)
    page = state / "quota_dashboard.html"
    payload = json.dumps(profiles, indent=2)
    page.write_text(
        TEMPLATE.read_text(encoding="utf-8").replace(
            EMPTY_DATA_LINE, "const PROFILES_DATA = " + payload + ";"
        ),
        encoding="utf-8",
    )
    return page


def test_model_discovery_cache_readers_follow_an_explicit_home(
    env: QuotaEnv, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An explicit home picks the page of that home for the default scan profile and the model list; the state variable still comes first."""
    assert "D3NEXUS_QUOTA_STATE_DIR" not in os.environ
    other = tmp_path / "other_home"
    for name in ("prof_a", "prof_b"):
        (other / "antigravity_homes" / name / ".gemini").mkdir(parents=True)
    active = {"status": "ACTIVE", "availableModels": ["gemini-4-carbon-medium"]}
    ambient_page = _seed_page(env.home / STATE_REL, {"prof_a": active})
    other_page = _seed_page(other / STATE_REL, {"prof_b": active})
    model_discovery = importlib.import_module("model_discovery")

    assert model_discovery._quota_dashboard_html_path(other) == other_page
    assert model_discovery._quota_dashboard_html_path() == ambient_page
    assert set(model_discovery.read_cached_quota_profiles(other)) == {"prof_b"}
    assert set(model_discovery.read_cached_quota_profiles()) == {"prof_a"}
    names = ["prof_a", "prof_b"]
    assert (
        model_discovery.choose_default_agy_profile(other, available_profiles=names)
        == "prof_b"
    )
    assert (
        model_discovery.choose_default_agy_profile(available_profiles=names) == "prof_a"
    )
    repo = tmp_path / "repo"
    repo.mkdir()
    found = model_discovery.discover_available_models(repo, real_home=other)
    assert found["agy_profile"] == "prof_b"

    outside = tmp_path / "outside" / "state"
    _seed_page(outside, {"prof_o": active})
    monkeypatch.setenv("D3NEXUS_QUOTA_STATE_DIR", str(outside))
    assert set(model_discovery.read_cached_quota_profiles(other)) == {"prof_o"}


def test_tasks_server_cache_readers_follow_an_explicit_home(
    env: QuotaEnv, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An explicit home picks the page of that home for the pool scan, the pool seed and the models cache; the state variable still comes first."""
    assert "D3NEXUS_QUOTA_STATE_DIR" not in os.environ
    other = tmp_path / "other_home"
    other_entry = {"status": "ACTIVE", "tier": "PRO"}
    ambient_page = _seed_page(env.home / STATE_REL, {"prof_a": {"status": "ACTIVE"}})
    other_page = _seed_page(other / STATE_REL, {"prof_b": other_entry})
    tasks_server = _import_check_tasks(monkeypatch)

    assert tasks_server._find_quota_dashboard_html(real_home=other) == other_page
    assert tasks_server._find_quota_dashboard_html() == ambient_page
    assert set(tasks_server._load_cached_quota_profiles_map(real_home=other)) == {
        "prof_b"
    }
    assert set(tasks_server._load_cached_quota_profiles_map()) == {"prof_a"}

    seeded: list[tuple[str, dict[str, Any]]] = []
    pool = SimpleNamespace(
        load_pool_config=lambda **_k: {"pool": []},
        detect_host_profile=lambda: None,
        add_profile=lambda *_a, **_k: {"pool": []},
        AgyPoolError=RuntimeError,
        sync_cached_quota=lambda name, entry, **_k: seeded.append((name, entry)),
    )
    monkeypatch.setattr(tasks_server, "_load_agy_profile_pool", lambda: pool)
    monkeypatch.setattr(
        tasks_server, "discover_antigravity_profiles", lambda *_a: ["prof_b"]
    )
    found = tasks_server.discover_agy_pool_candidates(real_home=other)
    assert [p["tier"] for p in found["profiles"]] == ["PRO"]
    tasks_server.add_agy_pool_profile("prof_b", real_home=other)
    assert seeded == [("prof_b", other_entry)]

    server = SimpleNamespace(agy_pool_real_home=other, workspace_root=tmp_path)
    signature = tasks_server.TasksServer._models_state_fingerprint(server, tmp_path)
    st = other_page.stat()
    assert signature[-1] == (st.st_mtime_ns, st.st_size)

    outside = tmp_path / "outside" / "state"
    _seed_page(outside, {"prof_o": {"status": "ACTIVE"}})
    monkeypatch.setenv("D3NEXUS_QUOTA_STATE_DIR", str(outside))
    assert set(tasks_server._load_cached_quota_profiles_map(real_home=other)) == {
        "prof_o"
    }
