"""Integration and unit tests for ADR 0002 two-round review caps and critic_priority deprecation.

Covers BDD scenarios:
- MRTR-HP-01: Kit defaults resolve two-round external review caps and forward-order cross-family eligibility
- MRTR-EC-01: Legacy review.critic_priority in personas.json loads non-fatally with deprecation warning and clears on --reset
- MRTR-AR-01: Config fixtures stay strictly inside tmp_path and single-family provider_priority warns about load-bearing exit 3
- MRTR-FR-01: dev_config.py review critic-priority refuses set mutations with exit 2 and leaves personas.json untouched
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEV_CONFIG_SCRIPT = SCRIPTS_DIR / "dev_config.py"
KIT_DEFAULTS_FILE = SCRIPTS_DIR / "personas.default.json"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import dev_config  # noqa: E402
import persona_config  # noqa: E402

DEPRECATION_WARNING = (
    "Legacy 'review.critic_priority' is deprecated under ADR 0002 and ignored; "
    "cross-family routing uses 'review.provider_priority'. "
    "Run 'dev-config review critic-priority --reset' to remove it."
)

_STRIP_ENV_VARS: tuple[str, ...] = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "D3NEXUS_LOCK_DIR",
    "AGY_PROFILE",
    "ANTIGRAVITY_PROFILE",
    "AGY_PROGRAMMER_MODEL",
    "AGY_PROGRAMMER_EFFORT",
    "AGY_ASSISTANT_MODEL",
)


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _isolated_env(home: Path) -> dict[str, str]:
    env = dict(os.environ)
    for key in _STRIP_ENV_VARS:
        env.pop(key, None)
    env["HOME"] = str(home)
    env["REAL_HOME"] = str(home)
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    return env


def _init_git_repo(repo: Path, env: dict[str, str]) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "-C", str(repo), "init", "-q", "-b", "main"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.email", "mrtr@example.com"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.name", "MRTR Test"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    (repo / "README.md").write_text("# MRTR Sandbox\n", encoding="utf-8")
    subprocess.run(
        ["git", "-C", str(repo), "add", "-A"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(repo), "commit", "-q", "-m", "Initial commit"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )


def _make_sandbox(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, Path, dict[str, str]]:
    home = tmp_path / "home"
    repo = tmp_path / "repo"
    home.mkdir(parents=True, exist_ok=True)
    for key in _STRIP_ENV_VARS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    env = _isolated_env(home)
    _init_git_repo(repo, env)
    return home, repo, env


def _run_dev_config(
    args: list[str], *, cwd: Path, env: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(DEV_CONFIG_SCRIPT), *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_mrtr_hp_01_kit_defaults_two_round_caps_and_cross_family_status_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[MRTR-HP-01] [Tier C - Integration] Kit defaults resolve two-round external review caps and forward-order cross-family eligibility."""
    home, repo, env = _make_sandbox(tmp_path, monkeypatch)

    kit_data = json.loads(KIT_DEFAULTS_FILE.read_text(encoding="utf-8"))
    assert kit_data["max_principal_review_passes"] == 2
    assert kit_data["max_cross_model_review_passes"] == 2
    assert kit_data["max_task_review_passes"] == 2
    assert kit_data["max_fix_passes"] == 1

    assert persona_config.DEFAULT_MAX_PRINCIPAL_REVIEW_PASSES == 2
    assert persona_config.DEFAULT_MAX_CROSS_MODEL_REVIEW_PASSES == 2

    resolved = persona_config.resolve_review_config(repo, real_home=home)
    assert resolved.limits.max_principal_review_passes == 2
    assert resolved.limits.max_cross_model_review_passes == 2
    assert resolved.limits.sources["max_principal_review_passes"] == "kit"
    assert resolved.limits.sources["max_cross_model_review_passes"] == "kit"
    assert resolved.max_rounds_for_kind("principal") == 2
    assert resolved.max_rounds_for_kind("code") == 2
    assert resolved.max_rounds_for_kind("epic") == 2

    res_status = _run_dev_config(["status", "--json"], cwd=repo, env=env)
    assert res_status.returncode == 0, res_status.stderr
    status_payload = json.loads(res_status.stdout)
    assert status_payload["review_limits"]["max_principal_review_passes"] == 2
    assert status_payload["review_limits"]["max_cross_model_review_passes"] == 2
    assert (
        status_payload["review_limits"]["sources"]["max_principal_review_passes"]
        == "kit"
    )
    assert (
        status_payload["review_limits"]["sources"]["max_cross_model_review_passes"]
        == "kit"
    )
    expected_cross = {
        "design_family": "google",
        "eligible": ["claude", "codex", "kiro"],
        "provider_priority": ["claude", "codex", "kiro", "agy"],
        "source": "kit",
    }
    assert status_payload["cross_family_review"] == expected_cross
    assert status_payload["critic"] == {
        **expected_cross,
        "order_source": "provider_priority",
    }

    res_review = _run_dev_config(["review"], cwd=repo, env=env)
    assert res_review.returncode == 0, res_review.stderr
    expected_line = (
        "Cross-family review eligible: claude, codex, kiro "
        "(design family: google; priority: claude, codex, kiro, agy)"
    )
    assert expected_line in res_review.stdout.splitlines()

    res_status_text = _run_dev_config(["status"], cwd=repo, env=env)
    assert res_status_text.returncode == 0, res_status_text.stderr
    assert expected_line in res_status_text.stdout.splitlines()


def test_mrtr_ec_01_legacy_critic_priority_non_fatal_warning_and_reset_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[MRTR-EC-01] [Tier C - Integration] Legacy review.critic_priority in personas.json loads non-fatally with deprecation warning and clears on --reset."""
    home, repo, env = _make_sandbox(tmp_path, monkeypatch)
    global_cfg = home / ".d3nexus" / "personas.json"
    project_cfg = repo / ".agents" / "config" / "personas.json"
    legacy_payload = {
        "schema_version": 1,
        "review": {
            "critic_priority": ["agy:poolA", "codex"],
            "provider_priority": ["codex", "claude"],
        },
    }
    _write_json(global_cfg, legacy_payload)
    _write_json(project_cfg, legacy_payload)

    res_before = _run_dev_config(["review", "--json"], cwd=repo, env=env)
    assert res_before.returncode == 0, res_before.stderr
    payload_before = json.loads(res_before.stdout)
    assert payload_before["warnings"].count(DEPRECATION_WARNING) == 1
    assert payload_before["cross_family_review"]["eligible"] == ["codex", "claude"]

    res_reset_proj = _run_dev_config(
        ["review", "critic-priority", "--reset", "--scope", "project"],
        cwd=repo,
        env=env,
    )
    assert res_reset_proj.returncode == 0, res_reset_proj.stderr
    assert "Reset review.critic_priority in project scope." in res_reset_proj.stdout
    proj_after = json.loads(project_cfg.read_text(encoding="utf-8"))
    assert "critic_priority" not in proj_after["review"]
    assert proj_after["review"]["provider_priority"] == ["codex", "claude"]

    # Global still holds legacy critic_priority, so warning persists until global is reset too.
    res_mid = _run_dev_config(["review", "--json"], cwd=repo, env=env)
    assert res_mid.returncode == 0, res_mid.stderr
    assert DEPRECATION_WARNING in json.loads(res_mid.stdout)["warnings"]

    res_reset_global = _run_dev_config(
        ["review", "critic-priority", "--reset", "--scope", "global"],
        cwd=repo,
        env=env,
    )
    assert res_reset_global.returncode == 0, res_reset_global.stderr
    assert "Reset review.critic_priority in global scope." in res_reset_global.stdout
    glob_after = json.loads(global_cfg.read_text(encoding="utf-8"))
    assert "critic_priority" not in glob_after["review"]
    assert glob_after["review"]["provider_priority"] == ["codex", "claude"]

    res_after = _run_dev_config(["review", "--json"], cwd=repo, env=env)
    assert res_after.returncode == 0, res_after.stderr
    warnings_after = json.loads(res_after.stdout)["warnings"]
    assert not any("critic_priority" in w for w in warnings_after)


def test_mrtr_ar_01_isolated_tmp_path_sentinel_and_single_family_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[MRTR-AR-01] [Tier C - Integration] Config fixtures stay strictly inside tmp_path and single-family provider_priority warns about load-bearing exit 3."""
    home, repo, env = _make_sandbox(tmp_path, monkeypatch)
    _write_json(
        home / ".d3nexus" / "personas.json",
        {
            "schema_version": 1,
            "overrides": {
                "ai_architect_reviewer": {"model": "claude-opus", "effort": "high"}
            },
            "review": {"provider_priority": ["claude", "kiro"]},
        },
    )

    tmp_resolved = tmp_path.resolve()
    resolved_home = persona_config.get_real_home().resolve()
    resolved_global = persona_config.global_config_path().resolve()
    resolved_project = persona_config.project_config_path(repo).resolve()
    lock_dir = persona_config.resolve_persona_lock_dir().resolve()
    lock_file = persona_config.persona_lock_path_for_target(resolved_global).resolve()

    assert resolved_home.is_relative_to(tmp_resolved)
    assert resolved_global.is_relative_to(tmp_resolved)
    assert resolved_project.is_relative_to(tmp_resolved)
    assert lock_dir.is_relative_to(tmp_resolved)
    assert lock_file.is_relative_to(tmp_resolved)

    res_status = _run_dev_config(["status", "--json"], cwd=repo, env=env)
    assert res_status.returncode == 0, res_status.stderr
    payload = json.loads(res_status.stdout)
    assert payload["cross_family_review"] == {
        "design_family": "anthropic",
        "eligible": [],
        "provider_priority": ["claude", "kiro"],
        "source": "global",
    }
    expected_fragment = (
        "no provider in review.provider_priority is known to be outside the 'anthropic' "
        "design model family; a load-bearing epic falls back to a same-family reviewer "
        "with a warning, and --strict-cross-family makes it stop with exit 3 instead."
    )
    assert any(expected_fragment in w for w in payload["warnings"])

    res_text = _run_dev_config(["status"], cwd=repo, env=env)
    assert res_text.returncode == 0, res_text.stderr
    assert (
        "Cross-family review eligible: none "
        "(design family: anthropic; priority: claude, kiro) "
        "— no provider outside the design family"
    ) in res_text.stdout.splitlines()


def test_mrtr_fr_01_critic_priority_refuses_set_with_exit_2_without_writing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[MRTR-FR-01] [Tier C - Integration] dev_config.py review critic-priority refuses set mutations with exit 2 and leaves personas.json untouched."""
    home, repo, env = _make_sandbox(tmp_path, monkeypatch)
    global_cfg = home / ".d3nexus" / "personas.json"
    project_cfg = repo / ".agents" / "config" / "personas.json"

    res_set = _run_dev_config(
        ["review", "critic-priority", "codex,agy", "--scope", "global"],
        cwd=repo,
        env=env,
    )
    assert res_set.returncode == 2
    assert "ADR 0002" in res_set.stderr
    assert "dev-config review priority" in res_set.stderr
    assert not global_cfg.exists()
    assert not project_cfg.exists()

    res_both = _run_dev_config(
        ["review", "critic-priority", "codex", "--reset", "--scope", "global"],
        cwd=repo,
        env=env,
    )
    assert res_both.returncode == 2
    assert "--reset" in res_both.stderr
    assert not global_cfg.exists()
    assert not project_cfg.exists()


class TestMrtrConfigAndLimitsIntegration:
    """[Tier C - Integration] Branch and integration coverage for ADR 0002 review config and limits."""

    def test_mrtr_hp_01_cross_family_candidates_forward_order_and_profile_pinning(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[MRTR-HP-01] cross_family_review_candidates partitions forward priority, skips ollama, and carries agy profile."""
        home, repo, _ = _make_sandbox(tmp_path, monkeypatch)
        _write_json(
            home / ".d3nexus" / "personas.json",
            {
                "schema_version": 1,
                "review": {
                    "provider_priority": ["agy", "codex", "claude", "kiro"],
                    "providers": {
                        "agy": {"model": "argon", "effort": "high", "profile": "poolA"}
                    },
                },
            },
        )
        review_cfg = persona_config.resolve_review_config(repo, real_home=home)
        models = persona_config.load_persona_config(repo, real_home=home)["models"]

        cross, same, notices = persona_config.cross_family_review_candidates(
            review_cfg, models, ["anthropic"]
        )
        assert [(c.provider, c.profile, c.family) for c in cross] == [
            ("agy", "poolA", "google"),
            ("codex", None, "openai"),
        ]
        assert [(c.provider, c.family) for c in same] == [
            ("claude", "anthropic"),
            ("kiro", "anthropic"),
        ]
        assert any(
            "claude deferred:" in n and "shares excluded family 'anthropic'" in n
            for n in notices
        )
        assert any(
            "kiro deferred:" in n and "shares excluded family 'anthropic'" in n
            for n in notices
        )

        # Synthetic config containing ollama in provider_priority still skips ollama cleanly.
        cfg_with_ollama = persona_config.ResolvedReviewConfig(
            provider_priority=("ollama", "agy", "codex"),
            providers=review_cfg.providers,
            quota_thresholds=review_cfg.quota_thresholds,
            limits=review_cfg.limits,
            sources=review_cfg.sources,
        )
        cross_no_ollama, _, _ = persona_config.cross_family_review_candidates(
            cfg_with_ollama, models, ["anthropic"]
        )
        assert [c.provider for c in cross_no_ollama] == ["agy", "codex"]

        # critic_candidates follows forward order and honors exclude_provider.
        crit_all, _ = persona_config.critic_candidates(
            review_cfg, models, ["anthropic"]
        )
        assert [(c.provider, c.profile) for c in crit_all] == [
            ("agy", "poolA"),
            ("codex", None),
        ]
        crit_filtered, _ = persona_config.critic_candidates(
            review_cfg, models, ["anthropic"], exclude_provider="codex"
        )
        assert [(c.provider, c.profile) for c in crit_filtered] == [("agy", "poolA")]

        # dev_config _cross_family_review_state formats pinned agy profile as agy:<profile>.
        state = dev_config._cross_family_review_state(review_cfg, models, "claude-opus")
        assert state == {
            "design_family": "anthropic",
            "eligible": ["agy:poolA", "codex"],
            "provider_priority": ["agy", "codex", "claude", "kiro"],
            "source": "global",
        }
        assert dev_config._cross_family_review_warnings(state) == []

    def test_mrtr_ec_01_malformed_legacy_critic_priority_tolerated_and_pruned_on_reset(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[MRTR-EC-01] Malformed legacy review.critic_priority values load non-fatally and --reset prunes empty review objects."""
        home, repo, env = _make_sandbox(tmp_path, monkeypatch)
        project_cfg = repo / ".agents" / "config" / "personas.json"
        global_cfg = home / ".d3nexus" / "personas.json"

        for bad_value in ("codex", 42, None, [], ["bogus", 7]):
            _write_json(
                project_cfg,
                {"schema_version": 1, "review": {"critic_priority": bad_value}},
            )
            cfg = persona_config.resolve_review_config(repo, real_home=home)
            assert cfg.provider_priority == ("claude", "codex", "kiro", "agy")
            warnings = persona_config.detect_legacy_warnings(
                repo, env={}, real_home=home
            )
            assert warnings.count(DEPRECATION_WARNING) == 1

        # Reset removes critic_priority and prunes empty review dict cleanly.
        res_reset = _run_dev_config(
            ["review", "critic-priority", "--reset", "--scope", "project"],
            cwd=repo,
            env=env,
        )
        assert res_reset.returncode == 0, res_reset.stderr
        assert "review" not in json.loads(project_cfg.read_text(encoding="utf-8"))

        # Resetting a scope whose file does not exist exits 0 without creating it.
        res_missing = _run_dev_config(
            ["review", "critic-priority", "--reset", "--scope", "global"],
            cwd=repo,
            env=env,
        )
        assert res_missing.returncode == 0, res_missing.stderr
        assert not global_cfg.exists()

    def test_mrtr_ar_01_unknown_model_and_unknown_author_family_classifications(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[MRTR-AR-01] Unknown provider model family is skipped and unknown design family defers all providers to same_family."""
        home, repo, _ = _make_sandbox(tmp_path, monkeypatch)
        _write_json(
            home / ".d3nexus" / "personas.json",
            {
                "schema_version": 1,
                "models": {
                    "mystery": {
                        "cli": "claude",
                        "id": "mystery-llm-v1",
                        "efforts": ["high"],
                    }
                },
                "overrides": {
                    "ai_architect_reviewer": {"model": "mystery", "effort": "high"}
                },
                "review": {
                    "provider_priority": ["codex", "agy"],
                    "providers": {
                        "codex": {"model": "mystery-llm-v2", "effort": "high"}
                    },
                },
            },
        )
        review_cfg = persona_config.resolve_review_config(repo, real_home=home)
        models = persona_config.load_persona_config(repo, real_home=home)["models"]

        cross_known, same_known, notices_known = (
            persona_config.cross_family_review_candidates(
                review_cfg, models, ["anthropic"]
            )
        )
        assert [c.provider for c in cross_known] == ["agy"]
        assert same_known == []
        assert (
            "codex skipped: model 'mystery-llm-v2' has unknown model family"
            in notices_known
        )

        # When excluded_families is empty (unknown author family), known providers defer to same_family.
        cross_unk, same_unk, notices_unk = (
            persona_config.cross_family_review_candidates(review_cfg, models, [])
        )
        assert cross_unk == []
        assert [c.provider for c in same_unk] == ["agy"]
        assert "agy deferred: author design family is unknown" in notices_unk
        assert (
            "codex skipped: model 'mystery-llm-v2' has unknown model family"
            in notices_unk
        )

        state = dev_config._cross_family_review_state(review_cfg, models, "mystery")
        assert state["design_family"] == "unknown"
        assert state["eligible"] == []
        warnings = dev_config._cross_family_review_warnings(state)
        assert len(warnings) == 1
        assert "the design model has no known family" in warnings[0]

    def test_mrtr_fr_01_refusals_preserve_existing_files_byte_identical(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """[MRTR-FR-01] Refused critic-priority invocations exit 2 and leave pre-existing personas.json files byte-identical."""
        home, repo, env = _make_sandbox(tmp_path, monkeypatch)
        global_cfg = home / ".d3nexus" / "personas.json"
        project_cfg = repo / ".agents" / "config" / "personas.json"
        _write_json(
            global_cfg,
            {"schema_version": 1, "review": {"provider_priority": ["codex", "claude"]}},
        )
        _write_json(
            project_cfg,
            {"schema_version": 1, "max_principal_review_passes": 2},
        )
        global_bytes = global_cfg.read_bytes()
        project_bytes = project_cfg.read_bytes()

        for argv in (
            ["review", "critic-priority", "codex,agy", "--scope", "global"],
            ["review", "critic-priority", "codex", "--scope", "project"],
            ["review", "critic-priority", "--scope", "global"],
            ["review", "critic-priority", "codex", "--reset", "--scope", "project"],
        ):
            res = _run_dev_config(argv, cwd=repo, env=env)
            assert res.returncode == 2, (
                f"Expected exit 2 for {argv}, got {res.returncode}"
            )
            assert global_cfg.read_bytes() == global_bytes
            assert project_cfg.read_bytes() == project_bytes

        # Direct in-process coverage of cmd_review_critic_priority and _print_cross_family_review_line branches.
        assert (
            dev_config.cmd_review_critic_priority(
                repo, entries=["codex"], reset=False, scope="global", real_home=home
            )
            == 2
        )
        assert "ADR 0002" in capsys.readouterr().err

        assert (
            dev_config.cmd_review_critic_priority(
                repo, entries=["codex"], reset=True, scope="global", real_home=home
            )
            == 2
        )
        assert "--reset" in capsys.readouterr().err

        _write_json(
            project_cfg,
            {"schema_version": 1, "review": {"critic_priority": ["codex"]}},
        )
        assert (
            dev_config.cmd_review_critic_priority(
                repo, entries=[], reset=True, scope="project", real_home=home
            )
            == 0
        )
        assert (
            "Reset review.critic_priority in project scope." in capsys.readouterr().out
        )
        assert "review" not in json.loads(project_cfg.read_text(encoding="utf-8"))

        dev_config._print_cross_family_review_line(
            {
                "design_family": "google",
                "eligible": ["claude", "codex"],
                "provider_priority": ["claude", "codex", "agy"],
            }
        )
        assert "Cross-family review eligible: claude, codex" in capsys.readouterr().out

        dev_config._print_cross_family_review_line(
            {
                "design_family": "anthropic",
                "eligible": [],
                "provider_priority": ["claude", "kiro"],
            }
        )
        assert "Cross-family review eligible: none" in capsys.readouterr().out
