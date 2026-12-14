"""Tests for model families, the critic priority setting and the dev-config critic surface.

Covers BDD scenarios:
- DTRP-HP-05: dev-config shows model families and the derived critic line
- DTRP-HP-06: An explicit critic priority is stored, shown and reset
- DTRP-EC-09: Model identifiers map to families by name
- DTRP-EC-10: Malformed critic priorities are rejected and store nothing
- DTRP-EC-11: Critic candidates follow the family rule and the reverse order
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any, NamedTuple

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEV_CONFIG_SCRIPT = SCRIPTS_DIR / "dev_config.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import persona_config  # noqa: E402

DERIVED_LINE = (
    "Critic eligible: codex, agy "
    "(design family: anthropic; derived: reverse of review priority)"
)
EXPLICIT_LINE = (
    "Critic eligible: agy:poolA, codex (design family: anthropic; explicit, global)"
)
NO_CANDIDATE_LINE = (
    "Critic eligible: none (design family: anthropic) "
    "— no provider outside the design family"
)
REVIEW_PRIORITY = ["agy", "codex", "claude", "kiro"]
PERSONA_KEYS = {"ai_architect_reviewer", "orchestrator", "programmer"}


class Sandbox(NamedTuple):
    """A home directory and a repository directory that live inside tmp_path."""

    home: Path
    repo: Path

    def run(self, *args: str) -> subprocess.CompletedProcess[str]:
        env = dict(os.environ)
        env["HOME"] = str(self.home)
        env["REAL_HOME"] = str(self.home)
        env["GIT_CONFIG_GLOBAL"] = os.devnull
        for key in (
            "AGY_PROFILE",
            "ANTIGRAVITY_PROFILE",
            "AGY_PROGRAMMER_MODEL",
            "AGY_PROGRAMMER_EFFORT",
            "AGY_ASSISTANT_MODEL",
        ):
            env.pop(key, None)
        return subprocess.run(
            [sys.executable, str(DEV_CONFIG_SCRIPT), *args],
            cwd=self.repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def layer_path(self, scope: str) -> Path:
        if scope == "global":
            return self.home / ".d3nexus" / "personas.json"
        return self.repo / ".agents" / "config" / "personas.json"

    def read_layer(self, scope: str) -> dict[str, Any]:
        path = self.layer_path(scope)
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}

    def write_layer(self, scope: str, data: dict[str, Any]) -> None:
        path = self.layer_path(scope)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"schema_version": 1, **data}
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    def write_pool(self, *profiles: str) -> None:
        path = self.home / ".d3nexus" / "agy_profiles.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        pool = [{"profile": name, "priority": i + 1} for i, name in enumerate(profiles)]
        path.write_text(
            json.dumps({"schema_version": 1, "pool": pool}) + "\n", encoding="utf-8"
        )

    def resolve(self) -> tuple[Any, dict[str, Any]]:
        review_cfg = persona_config.resolve_review_config(
            self.repo, real_home=self.home
        )
        models = persona_config.load_persona_config(self.repo, real_home=self.home)[
            "models"
        ]
        return review_cfg, models


@pytest.fixture
def sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Sandbox:
    home = tmp_path / "home"
    repo = tmp_path / "repo"
    home.mkdir()
    repo.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    return Sandbox(home=home, repo=repo)


def _ok(result: subprocess.CompletedProcess[str]) -> subprocess.CompletedProcess[str]:
    assert result.returncode == 0, result.stderr
    return result


def _arrange_review_settings(
    sandbox: Sandbox, design_alias: str = "claude-opus"
) -> None:
    """Set the review settings of the BDD suite and bind the design persona."""
    _ok(sandbox.run("review", "priority", ",".join(REVIEW_PRIORITY)))
    _ok(sandbox.run("set", "ai_architect_reviewer", design_alias, "high"))


def test_live_store_sentinel_resolves_real_home_inside_tmp_path(
    sandbox: Sandbox, tmp_path: Path
) -> None:
    """[Sentinel] [Tier A - Unit] No layer is written before HOME resolves inside tmp_path."""
    assert persona_config.get_real_home().is_relative_to(tmp_path)
    assert persona_config.global_config_path().is_relative_to(tmp_path)
    assert not sandbox.layer_path("global").exists()


def test_dtrp_hp_05_dev_config_shows_families_and_the_derived_critic_line(
    sandbox: Sandbox,
) -> None:
    """[DTRP-HP-05] [Tier C - Integration] dev-config shows model families and the derived critic line."""
    _arrange_review_settings(sandbox)

    models = json.loads(_ok(sandbox.run("models", "--json")).stdout)["models"]
    families = {entry["alias"]: entry["family"] for entry in models}
    assert families["claude-opus"] == "anthropic"
    assert families["codex-gpt"] == "openai"
    assert families["argon"] == "google"

    review = _ok(sandbox.run("review"))
    assert DERIVED_LINE in review.stdout.splitlines()

    status = json.loads(_ok(sandbox.run("status", "--json")).stdout)
    assert status["critic"]["eligible"] == ["codex", "agy"]
    assert set(status["personas"]) == PERSONA_KEYS
    assert len(status["personas"]) == len(PERSONA_KEYS)


@pytest.mark.parametrize(
    ("text_args", "json_args"),
    [
        pytest.param(("review",), ("review", "status", "--json"), id="review"),
        pytest.param(("status",), ("status", "--json"), id="status"),
    ],
)
def test_dtrp_hp_05_critic_line_follows_the_review_summary_in_text_and_json(
    sandbox: Sandbox, text_args: tuple[str, ...], json_args: tuple[str, ...]
) -> None:
    """[DTRP-HP-05] [Tier C - Integration] review and status print the critic line and the critic object."""
    _arrange_review_settings(sandbox)

    lines = _ok(sandbox.run(*text_args)).stdout.splitlines()
    summary = next(i for i, ln in enumerate(lines) if ln.startswith("External review"))
    assert lines.index(DERIVED_LINE) > summary

    payload = json.loads(_ok(sandbox.run(*json_args)).stdout)
    assert payload["critic"] == {
        "design_family": "anthropic",
        "eligible": ["codex", "agy"],
        "order_source": "derived",
        "source": "derived",
    }
    assert not [w for w in payload["warnings"] if w.startswith("Critic")]


def test_dtrp_hp_05_kit_default_binding_derives_the_critic_line_for_google(
    sandbox: Sandbox,
) -> None:
    """[DTRP-HP-05] [Tier C - Integration] The kit default design persona is a google model, so claude and kiro stay eligible."""
    status = json.loads(_ok(sandbox.run("status", "--json")).stdout)
    assert status["critic"]["design_family"] == "google"
    assert status["critic"]["eligible"] == ["kiro", "codex", "claude"]
    text = _ok(sandbox.run("review")).stdout
    assert (
        "Critic eligible: kiro, codex, claude "
        "(design family: google; derived: reverse of review priority)"
    ) in text.splitlines()


def test_dtrp_hp_05_no_eligible_provider_prints_the_none_line_and_warns(
    sandbox: Sandbox,
) -> None:
    """[DTRP-HP-05] [Tier C - Integration] With only same-family providers the line says none and a warning is added."""
    _ok(sandbox.run("review", "priority", "claude,kiro"))
    _ok(sandbox.run("set", "ai_architect_reviewer", "claude-opus", "high"))

    assert NO_CANDIDATE_LINE in _ok(sandbox.run("review")).stdout.splitlines()
    payload = json.loads(_ok(sandbox.run("review", "status", "--json")).stdout)
    assert payload["critic"]["eligible"] == []
    assert any("no provider is eligible" in w for w in payload["warnings"])


def test_dtrp_hp_05_first_critic_entry_matching_the_first_review_provider_warns(
    sandbox: Sandbox,
) -> None:
    """[DTRP-HP-05] [Tier C - Integration] A critic that starts on the first review provider is flagged."""
    _ok(sandbox.run("review", "priority", "codex,agy"))
    _ok(sandbox.run("set", "ai_architect_reviewer", "claude-opus", "high"))

    payload = json.loads(_ok(sandbox.run("status", "--json")).stdout)
    assert payload["critic"]["eligible"] == ["agy", "codex"]
    assert not any("first review provider" in w for w in payload["warnings"])

    _ok(sandbox.run("review", "critic-priority", "codex"))
    payload = json.loads(_ok(sandbox.run("status", "--json")).stdout)
    assert any("first review provider" in w for w in payload["warnings"])


def test_dtrp_hp_05_models_show_a_family_column_and_flag_unknown_families(
    sandbox: Sandbox,
) -> None:
    """[DTRP-HP-05] [Tier C - Integration] models prints Family last and warns for an entry with no family."""
    _ok(sandbox.run("models", "add", "zeta", "--cli", "claude", "--id", "zeta-9"))

    text = _ok(sandbox.run("models")).stdout.splitlines()
    assert text[0].split()[-1] == "Family"
    row = next(ln for ln in text if ln.startswith("zeta "))
    assert row.split()[-1] == "unknown"
    assert [ln for ln in text if ln.startswith("Warning:") and "zeta" in ln]
    claude_row = next(ln for ln in text if ln.startswith("claude-opus "))
    assert claude_row.split()[-1] == "anthropic"

    payload = json.loads(_ok(sandbox.run("models", "--json")).stdout)
    assert {e["alias"]: e["family"] for e in payload["models"]}["zeta"] == "unknown"

    _ok(
        sandbox.run(
            "models",
            "add",
            "zeta",
            "--cli",
            "claude",
            "--id",
            "zeta-9",
            "--family",
            "local",
        )
    )
    text_after = _ok(sandbox.run("models")).stdout
    assert "Warning:" not in text_after
    assert sandbox.read_layer("global")["models"]["zeta"]["family"] == "local"


def test_dtrp_ec_09_models_add_rejects_an_unknown_family_and_stores_nothing(
    sandbox: Sandbox,
) -> None:
    """[DTRP-EC-09] [Tier C - Integration] A family outside the four allowed values is refused."""
    result = sandbox.run(
        "models", "add", "bad", "--cli", "claude", "--id", "x-1", "--family", "bogus"
    )
    assert result.returncode == 1
    assert "bogus" in result.stderr
    assert not sandbox.layer_path("global").exists()


def test_dtrp_hp_06_an_explicit_critic_priority_is_stored_shown_and_reset(
    sandbox: Sandbox,
) -> None:
    """[DTRP-HP-06] [Tier C - Integration] An explicit critic priority is stored, shown and reset."""
    _arrange_review_settings(sandbox)
    sandbox.write_pool("poolA")

    stored = _ok(
        sandbox.run("review", "critic-priority", "agy:poolA,codex", "--scope", "global")
    )
    assert "Warning" not in stored.stderr
    assert sandbox.read_layer("global")["review"]["critic_priority"] == [
        "agy:poolA",
        "codex",
    ]
    assert EXPLICIT_LINE in _ok(sandbox.run("review")).stdout.splitlines()
    payload = json.loads(_ok(sandbox.run("status", "--json")).stdout)
    assert payload["critic"] == {
        "design_family": "anthropic",
        "eligible": ["agy:poolA", "codex"],
        "order_source": "explicit",
        "source": "global",
    }

    _ok(sandbox.run("review", "critic-priority", "--reset", "--scope", "global"))
    assert "critic_priority" not in sandbox.read_layer("global").get("review", {})
    assert DERIVED_LINE in _ok(sandbox.run("review")).stdout.splitlines()


def test_dtrp_hp_06_the_project_scope_replaces_the_global_list(
    sandbox: Sandbox,
) -> None:
    """[DTRP-HP-06] [Tier C - Integration] Both scopes store the list and the project list replaces the global one."""
    _arrange_review_settings(sandbox)
    _ok(sandbox.run("review", "critic-priority", "codex,agy"))
    _ok(sandbox.run("review", "critic-priority", "agy", "--scope", "project"))

    assert sandbox.read_layer("project")["review"]["critic_priority"] == ["agy"]
    payload = json.loads(_ok(sandbox.run("status", "--json")).stdout)
    assert payload["critic"]["eligible"] == ["agy"]
    assert payload["critic"]["source"] == "project"
    review_cfg, _ = sandbox.resolve()
    assert review_cfg.critic_priority == ("agy",)
    assert review_cfg.sources["critic_priority"] == "project"

    _ok(sandbox.run("review", "critic-priority", "--reset", "--scope", "project"))
    assert "critic_priority" not in sandbox.layer_path("project").read_text()
    review_cfg, _ = sandbox.resolve()
    assert review_cfg.critic_priority == ("codex", "agy")
    assert review_cfg.sources["critic_priority"] == "global"


def test_dtrp_hp_06_a_global_write_masked_by_the_project_list_warns(
    sandbox: Sandbox,
) -> None:
    """[DTRP-HP-06] [Tier C - Integration] A global critic priority masked by the project list warns on stderr."""
    _arrange_review_settings(sandbox)
    _ok(sandbox.run("review", "critic-priority", "agy", "--scope", "project"))

    result = _ok(sandbox.run("review", "critic-priority", "codex", "--scope", "global"))

    assert "masks global review.critic_priority with ['agy']" in result.stderr
    assert sandbox.read_layer("global")["review"]["critic_priority"] == ["codex"]


def test_dtrp_hp_06_an_entry_outside_the_pool_or_in_the_design_family_warns(
    sandbox: Sandbox,
) -> None:
    """[DTRP-HP-06] [Tier C - Integration] The list is stored and a warning names each doubtful entry."""
    _arrange_review_settings(sandbox)
    sandbox.write_pool("poolA")

    result = _ok(sandbox.run("review", "critic-priority", "agy:ghost,claude,codex"))
    warnings = [ln for ln in result.stderr.splitlines() if ln.startswith("Warning:")]
    assert any("ghost" in w and "pool" in w for w in warnings)
    assert any("claude" in w and "anthropic" in w for w in warnings)
    assert not any("codex" in w for w in warnings)
    assert sandbox.read_layer("global")["review"]["critic_priority"] == [
        "agy:ghost",
        "claude",
        "codex",
    ]


@pytest.mark.parametrize(
    ("entries", "scope", "fragment"),
    [
        pytest.param("gemini,codex", "global", "gemini", id="unknown-provider"),
        pytest.param(
            "codex:work",
            "global",
            "a profile suffix is accepted for agy only",
            id="suffix-on-codex",
        ),
        pytest.param(
            "codex,codex", "project", "Duplicate entry 'codex'", id="duplicate"
        ),
        pytest.param("agy:a b", "global", "Invalid profile 'a b'", id="bad-profile"),
        pytest.param("agy:", "project", "Invalid profile ''", id="empty-profile"),
        pytest.param(",", "global", "non-empty list", id="empty-list"),
    ],
)
def test_dtrp_ec_10_malformed_critic_priorities_are_rejected_and_store_nothing(
    sandbox: Sandbox, entries: str, scope: str, fragment: str
) -> None:
    """[DTRP-EC-10] [Tier C - Integration] Each malformed list exits 1, names the problem and stores nothing."""
    _arrange_review_settings(sandbox)
    before = sandbox.read_layer("global")

    result = sandbox.run("review", "critic-priority", entries, "--scope", scope)

    assert result.returncode == 1
    assert fragment in result.stderr
    assert sandbox.read_layer("global") == before
    assert not sandbox.layer_path("project").exists()


@pytest.mark.parametrize(
    ("args", "fragment"),
    [
        pytest.param((), "at least one entry", id="nothing-to-store"),
        pytest.param(("codex", "--reset"), "--reset", id="entries-with-reset"),
    ],
)
def test_dtrp_ec_10_critic_priority_usage_errors_exit_one(
    sandbox: Sandbox, args: tuple[str, ...], fragment: str
) -> None:
    """[DTRP-EC-10] [Tier C - Integration] A call with nothing to store, or with entries and --reset, exits 1."""
    result = sandbox.run("review", "critic-priority", *args)
    assert result.returncode == 1
    assert fragment in result.stderr
    assert not sandbox.layer_path("global").exists()


@pytest.mark.parametrize(
    ("stored", "fragment"),
    [
        pytest.param([], "non-empty list", id="empty-list"),
        pytest.param("codex", "non-empty list", id="not-a-list"),
        pytest.param(["gemini"], "gemini", id="unknown-provider"),
        pytest.param([7], "Invalid provider '7'", id="not-a-string"),
        pytest.param(["codex", "codex"], "Duplicate entry 'codex'", id="duplicate"),
        pytest.param(
            ["agy:a", "agy:a"], "Duplicate entry 'agy:a'", id="duplicate-profile"
        ),
        pytest.param(["codex:work"], "agy only", id="suffix-on-codex"),
        pytest.param(["agy:a b"], "Invalid profile 'a b'", id="bad-profile"),
    ],
)
def test_dtrp_ec_10_a_stored_malformed_list_is_rejected_when_the_layer_loads(
    sandbox: Sandbox, stored: Any, fragment: str
) -> None:
    """[DTRP-EC-10] [Tier A - Unit] The layer reader applies the same rules as the command."""
    sandbox.write_layer("global", {"review": {"critic_priority": stored}})
    with pytest.raises(persona_config.PersonaConfigError, match=re.escape(fragment)):
        persona_config.resolve_review_config(sandbox.repo, real_home=sandbox.home)


@pytest.mark.parametrize(
    ("identifier", "family"),
    [
        pytest.param("claude-opus-5-5", "anthropic", id="claude"),
        pytest.param("opus", "anthropic", id="opus"),
        pytest.param("claude-fable-5-2", "anthropic", id="fable"),
        pytest.param("gpt-6.1-sol", "openai", id="gpt"),
        pytest.param("gemini-4-hydrogen-xhigh", "google", id="gemini"),
        pytest.param("qwen38-reviewer:latest", "local", id="qwen-tag"),
        pytest.param("zeta-9", None, id="unknown"),
    ],
)
def test_dtrp_ec_09_model_identifiers_map_to_families_by_name(
    identifier: str, family: str | None
) -> None:
    """[DTRP-EC-09] [Tier A - Unit] Model identifiers map to families by name."""
    assert persona_config.derive_model_family(identifier) == family


@pytest.mark.parametrize(
    ("identifier", "family"),
    [
        pytest.param("SONNET-5", "anthropic", id="case-insensitive"),
        pytest.param("claude-haiku-4", "anthropic", id="haiku"),
        pytest.param("mythos-1", "anthropic", id="mythos"),
        pytest.param("o1-mini", "openai", id="o1-prefix"),
        pytest.param("o3", "openai", id="o3-prefix"),
        pytest.param("o4-mini", "openai", id="o4-prefix"),
        pytest.param("gpt-5", "openai", id="gpt-prefix"),
        pytest.param("codex-mini", "openai", id="codex"),
        pytest.param("my-gpt", None, id="gpt-must-be-a-prefix"),
        pytest.param("gemma4:31b-it-qat", "local", id="gemma-tag"),
        pytest.param("llama3", "local", id="llama"),
        pytest.param("mixtral:8x7b", "local", id="colon-only"),
        pytest.param("claude-3:latest", "anthropic", id="anthropic-before-colon"),
        pytest.param("", None, id="empty"),
    ],
)
def test_dtrp_ec_09_each_family_rule_matches_in_order(
    identifier: str, family: str | None
) -> None:
    """[DTRP-EC-09] [Tier A - Unit] Every marker of every family is matched, anthropic first and local last."""
    assert persona_config.derive_model_family(identifier) == family
    assert set(persona_config.MODEL_FAMILIES) == {
        "anthropic",
        "openai",
        "google",
        "local",
    }


def test_dtrp_ec_09_model_family_for_resolves_alias_override_and_name(
    sandbox: Sandbox,
) -> None:
    """[DTRP-EC-09] [Tier A - Unit] model_family_for prefers an alias, then an id match with family, then the name."""
    _, models = sandbox.resolve()
    assert persona_config.model_family_for("argon", models) == "google"

    custom = {
        **models,
        "local-rev": {
            "cli": "agy",
            "id": "zeta-9",
            "efforts": ["none"],
            "family": "local",
        },
        "tagged": {
            "cli": "agy",
            "id": "zeta-{effort}",
            "efforts": ["low", "high"],
            "family": "local",
        },
        "overridden": {
            "cli": "claude",
            "id": "claude-x",
            "efforts": ["none"],
            "family": "openai",
        },
    }
    assert persona_config.model_family_for("local-rev", custom) == "local"
    assert persona_config.model_family_for("overridden", custom) == "openai"
    assert persona_config.model_family_for("zeta-high", custom) == "local"
    assert persona_config.model_family_for("zeta-medium", custom) is None
    assert persona_config.model_family_for("claude-opus-5.5", custom) == "anthropic"
    assert persona_config.model_family_for("opus", custom) == "anthropic"


def test_dtrp_ec_09_a_catalogue_family_outside_the_four_values_is_rejected(
    sandbox: Sandbox,
) -> None:
    """[DTRP-EC-09] [Tier A - Unit] The catalogue validator accepts only the four families."""
    entry = {"cli": "claude", "id": "x-1", "efforts": ["none"], "family": "bogus"}
    sandbox.write_layer("global", {"models": {"bad": entry}})
    with pytest.raises(persona_config.PersonaConfigError, match="bogus"):
        persona_config.load_persona_config(sandbox.repo, real_home=sandbox.home)


def test_dtrp_ec_11_critic_candidates_follow_the_family_rule_and_the_reverse_order(
    sandbox: Sandbox,
) -> None:
    """[DTRP-EC-11] [Tier A - Unit] Critic candidates follow the family rule and the reverse order."""
    sandbox.write_layer("global", {"review": {"provider_priority": REVIEW_PRIORITY}})
    review_cfg, models = sandbox.resolve()
    assert review_cfg.critic_priority == ()
    assert review_cfg.sources["critic_priority"] == "derived"

    def providers(families: list[str], **kwargs: Any) -> list[str]:
        found, _ = persona_config.critic_candidates(
            review_cfg, models, families, **kwargs
        )
        return [c.provider for c in found]

    assert providers(["anthropic"]) == ["codex", "agy"]
    assert providers(["google"]) == ["kiro", "claude", "codex"]
    assert providers([]) == []
    assert providers(["anthropic"], exclude_provider="codex") == ["agy"]

    _, notices = persona_config.critic_candidates(review_cfg, models, ["anthropic"])
    shared = [n for n in notices if "design family" in n]
    assert len(shared) == 2
    assert "kiro" in shared[0] and "claude" in shared[1]


def test_dtrp_ec_11_candidates_carry_the_binding_model_and_family(
    sandbox: Sandbox,
) -> None:
    """[DTRP-EC-11] [Tier A - Unit] Each candidate states the resolved model id and family of its binding."""
    sandbox.write_layer("global", {"review": {"provider_priority": REVIEW_PRIORITY}})
    review_cfg, models = sandbox.resolve()
    found, _ = persona_config.critic_candidates(review_cfg, models, ["anthropic"])
    assert found == [
        persona_config.CriticCandidate("codex", None, "gpt-6.1-sol", "openai"),
        persona_config.CriticCandidate("agy", None, "gemini-4-argon-high", "google"),
    ]


def test_dtrp_ec_11_an_explicit_list_is_walked_in_order_and_ignores_the_exclusion(
    sandbox: Sandbox,
) -> None:
    """[DTRP-EC-11] [Tier A - Unit] The explicit order wins, pins agy profiles and drops same-family entries."""
    sandbox.write_layer(
        "global",
        {
            "review": {
                "provider_priority": REVIEW_PRIORITY,
                "critic_priority": ["agy:poolA", "claude", "codex"],
            }
        },
    )
    review_cfg, models = sandbox.resolve()
    assert review_cfg.critic_priority == ("agy:poolA", "claude", "codex")
    assert review_cfg.sources["critic_priority"] == "global"

    found, notices = persona_config.critic_candidates(
        review_cfg, models, ["anthropic"], exclude_provider="codex"
    )
    assert [(c.provider, c.profile) for c in found] == [
        ("agy", "poolA"),
        ("codex", None),
    ]
    assert len(notices) == 1
    assert "claude" in notices[0] and "design family" in notices[0]


def test_dtrp_ec_11_a_provider_whose_model_has_no_family_is_dropped_with_a_notice(
    sandbox: Sandbox,
) -> None:
    """[DTRP-EC-11] [Tier A - Unit] A binding whose model name maps to no family is never a candidate."""
    sandbox.write_layer(
        "global",
        {
            "review": {
                "provider_priority": REVIEW_PRIORITY,
                "providers": {"codex": {"model": "zeta-9", "effort": "high"}},
            }
        },
    )
    review_cfg, models = sandbox.resolve()
    found, notices = persona_config.critic_candidates(review_cfg, models, ["anthropic"])
    assert [c.provider for c in found] == ["agy"]
    assert any(
        "codex" in n and "zeta-9" in n and "no known family" in n for n in notices
    )


def test_dtrp_ec_11_a_catalogue_family_override_decides_eligibility(
    sandbox: Sandbox,
) -> None:
    """[DTRP-EC-11] [Tier A - Unit] The catalogue family of a resolved model id is honoured."""
    sandbox.write_layer(
        "global",
        {
            "models": {
                "mine": {
                    "cli": "codex",
                    "id": "zeta-{effort}",
                    "efforts": ["high"],
                    "family": "anthropic",
                }
            },
            "review": {
                "provider_priority": ["codex", "agy"],
                "providers": {"codex": {"model": "mine", "effort": "high"}},
            },
        },
    )
    review_cfg, models = sandbox.resolve()
    found, _ = persona_config.critic_candidates(review_cfg, models, ["anthropic"])
    assert [c.provider for c in found] == ["agy"]
    assert found[0].family == "google"
