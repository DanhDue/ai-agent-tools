"""Tier A tests of the critic reply, record and design-family contracts in critic_review.py."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import vint_support

import dtrp_support as ds

SHA = "0123456789abcdef0123456789abcdef01234567"
UTC_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|\+00:00)$")


@pytest.fixture(autouse=True)
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep every persona-configuration read inside `tmp_path`."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    yield


def critic() -> ModuleType:
    """`critic_review.py`, imported in the test body so a missing module fails the test."""
    return vint_support.load_script_module("critic_review")


def persona_config() -> ModuleType:
    return vint_support.load_script_module("design_risks").persona_config_module()


def reply(**overrides: Any) -> dict[str, Any]:
    """A valid critic reply for `SHA`."""
    return {
        "candidate_sha": SHA,
        "position": "concerns",
        "strongest_objection": "src/calc.py:2 hides the rounding rule in a default.",
        "assumptions_introduced": [
            {"assumption": "Callers pass ints", "breaks_if_wrong": "add truncates"}
        ],
        "maintainability_cost": "A second rounding site needs the same default.",
        "simpler_alternative": "Round in the caller.",
        "would_a_stranger_understand": "no",
        "stranger_missing": "Why the default is 2.",
        **overrides,
    }


def without(payload: dict[str, Any], *names: str) -> dict[str, Any]:
    return {key: value for key, value in payload.items() if key not in names}


def output(payload: Any) -> str:
    """Provider output that ends with `payload` in a fenced json block."""
    return f"Review prose.\n\n```json\n{json.dumps(payload)}\n```\n"


def record_for(
    cr: ModuleType,
    target: str,
    *,
    provider: str = "codex",
    pinned: str | None = None,
    profile: str = "default",
) -> dict[str, Any]:
    candidate = persona_config().CriticCandidate(provider, pinned, "gpt-5-5", "openai")
    return cr.build_record(
        reply(),
        target=target,
        bound_sha="b" * 64,
        head_sha=SHA,
        candidate=candidate,
        profile=profile,
        design_models=["claude-opus-5-5"],
        design_family=["anthropic"],
        design_model_source="hld",
    )


def test_dtrp_ec_12_a_critic_reply_is_accepted_only_with_a_valid_final_json_block() -> (
    None
):
    """[DTRP-EC-12] [Tier A - Unit] A critic reply is accepted only with a valid final JSON block."""
    cr = critic()
    no_block = cr.parse_reply("I have no objection.", SHA)
    bad_position = cr.parse_reply(output(reply(position="maybe")), SHA)
    wrong_sha = cr.parse_reply(output(reply(candidate_sha="ffffffff")), SHA)
    accepted = cr.parse_reply(
        output(reply(candidate_sha="0123456789ab", position="oppose")), SHA
    )

    assert no_block[0] is None and "no json block" in no_block[1]
    assert bad_position[0] is None and "position" in bad_position[1]
    assert wrong_sha[0] is None and "candidate_sha" in wrong_sha[1]
    assert accepted[1] == ""
    assert accepted[0] is not None and accepted[0]["position"] == "oppose"


PARSE_CASES = [
    ("empty-output", "", "no json block"),
    ("other-fence", f"```text\n{json.dumps(reply())}\n```\n", "no json block"),
    ("unclosed-block", f"```json\n{json.dumps(reply())}\n", "no json block"),
    ("broken-json", "```json\n{not json\n```\n", "json block is not valid JSON"),
    ("empty-block", "```json\n```\n", "json block is not valid JSON"),
    ("array", output([reply()]), "json block is not an object"),
    (
        "wrong-type",
        output(reply(maintainability_cost=3)),
        "field 'maintainability_cost' is missing or has the wrong type",
    ),
    (
        "short-prefix",
        output(reply(candidate_sha=SHA[:6])),
        f"candidate_sha {SHA[:6]} is not HEAD",
    ),
    (
        "other-commit",
        output(reply(candidate_sha="0123457")),
        "candidate_sha 0123457 is not HEAD",
    ),
    (
        "longer-than-head",
        output(reply(candidate_sha=SHA + "0")),
        f"candidate_sha {SHA}0 is not HEAD",
    ),
    (
        "last-block-wins",
        output(reply()) + output(reply(position="maybe")),
        "position 'maybe' is not valid",
    ),
    ("earlier-block-ignored", output(reply(position="maybe")) + output(reply()), ""),
    ("full-sha", output(reply(candidate_sha=SHA)), ""),
    ("seven-character-prefix", output(reply(candidate_sha=SHA[:7])), ""),
    ("twelve-character-prefix", output(reply(candidate_sha=SHA[:12])), ""),
    ("crlf-line-endings", output(reply()).replace("\n", "\r\n"), ""),
]


@pytest.mark.parametrize(
    ("text", "expected"),
    [pytest.param(text, expected, id=name) for name, text, expected in PARSE_CASES],
)
def test_dtrp_ec_12_b_parse_reply_returns_each_reason_and_never_raises(
    text: str, expected: str
) -> None:
    """[DTRP-EC-12] [Tier A - Unit] parse_reply returns each reason and never raises on provider output."""
    parsed, reason = critic().parse_reply(text, SHA)

    assert reason == expected
    assert (parsed is None) == bool(expected)
    if parsed is not None:
        assert parsed["position"] == "concerns"


REPLY_CASES = [
    ("list", ["a"], "json block is not an object"),
    ("null", None, "json block is not an object"),
    ("bad-position", reply(position="maybe"), "position 'maybe' is not valid"),
    ("missing-position", without(reply(), "position"), "position 'None' is not valid"),
    ("empty-objection", reply(strongest_objection=""), "strongest_objection is empty"),
    (
        "blank-objection",
        reply(strongest_objection="  "),
        "strongest_objection is empty",
    ),
    (
        "missing-objection",
        without(reply(), "strongest_objection"),
        "strongest_objection is empty",
    ),
    (
        "empty-sha",
        reply(candidate_sha=""),
        "field 'candidate_sha' is missing or has the wrong type",
    ),
    (
        "numeric-sha",
        reply(candidate_sha=5),
        "field 'candidate_sha' is missing or has the wrong type",
    ),
    (
        "assumptions-number",
        reply(assumptions_introduced=17),
        "field 'assumptions_introduced' is missing or has the wrong type",
    ),
    (
        "assumptions-missing",
        without(reply(), "assumptions_introduced"),
        "field 'assumptions_introduced' is missing or has the wrong type",
    ),
    (
        "assumption-item-not-object",
        reply(assumptions_introduced=["x"]),
        "field 'assumptions_introduced' is missing or has the wrong type",
    ),
    (
        "assumption-item-without-assumption",
        reply(assumptions_introduced=[{"breaks_if_wrong": "x"}]),
        "field 'assumptions_introduced' is missing or has the wrong type",
    ),
    (
        "assumption-item-empty-assumption",
        reply(assumptions_introduced=[{"assumption": "", "breaks_if_wrong": "x"}]),
        "field 'assumptions_introduced' is missing or has the wrong type",
    ),
    (
        "assumption-item-breaks-not-text",
        reply(assumptions_introduced=[{"assumption": "a", "breaks_if_wrong": 1}]),
        "field 'assumptions_introduced' is missing or has the wrong type",
    ),
    (
        "cost-missing",
        without(reply(), "maintainability_cost"),
        "field 'maintainability_cost' is missing or has the wrong type",
    ),
    (
        "alternative-number",
        reply(simpler_alternative=7),
        "field 'simpler_alternative' is missing or has the wrong type",
    ),
    (
        "stranger-maybe",
        reply(would_a_stranger_understand="maybe"),
        "field 'would_a_stranger_understand' is missing or has the wrong type",
    ),
    (
        "stranger-missing-null",
        reply(stranger_missing=None),
        "field 'stranger_missing' is missing or has the wrong type",
    ),
    (
        "stranger-fields-in-contract-order",
        reply(would_a_stranger_understand="maybe", stranger_missing=None),
        "field 'stranger_missing' is missing or has the wrong type",
    ),
    (
        "first-reason-wins",
        reply(position="maybe", strongest_objection="", stranger_missing=None),
        "position 'maybe' is not valid",
    ),
    ("valid", reply(), ""),
    ("no-objection", reply(position="no-objection", strongest_objection="none"), ""),
    ("oppose", reply(position="oppose"), ""),
    ("empty-assumptions", reply(assumptions_introduced=[]), ""),
    (
        "stranger-yes",
        reply(would_a_stranger_understand="yes", stranger_missing="none"),
        "",
    ),
]


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        pytest.param(payload, expected, id=name)
        for name, payload, expected in REPLY_CASES
    ],
)
def test_dtrp_ec_12_c_validate_reply_returns_the_first_reason_or_an_empty_string(
    payload: Any, expected: str
) -> None:
    """[DTRP-EC-12] [Tier A - Unit] validate_reply returns an empty string or the first reason."""
    assert critic().validate_reply(payload) == expected


@pytest.mark.parametrize("target", ["code", "design"])
@pytest.mark.parametrize(
    ("provider", "pinned", "profile"),
    [("codex", None, "default"), ("agy", "poolA", "poolA")],
)
def test_dtrp_ec_12_d_a_record_built_for_any_candidate_profile_passes_validation(
    target: str, provider: str, pinned: str | None, profile: str
) -> None:
    """[DTRP-EC-12] [Tier A - Unit] A record for an unpinned and a pinned agy candidate passes validate_record."""
    cr = critic()
    record = record_for(cr, target, provider=provider, pinned=pinned, profile=profile)

    assert cr.validate_record(record, target) == ""
    assert record["profile"] == profile
    assert (record["provider"], record["model"], record["family"]) == (
        provider,
        "gpt-5-5",
        "openai",
    )
    assert record["schema_version"] == 1
    assert record["target"] == target
    assert record["head_sha"] == SHA
    assert record["design_model"] == ["claude-opus-5-5"]
    assert record["design_family"] == ["anthropic"]
    assert record["design_model_source"] == "hld"
    assert UTC_STAMP.match(record["recorded_at"])
    bound, other = ("code_tree_sha", "design_sha")[:: 1 if target == "code" else -1]
    assert record[bound] == "b" * 64
    assert other not in record
    assert cr.validate_record({**record, "profile": None}, target) == (
        "field 'profile' is missing or has the wrong type"
    )


def test_dtrp_ec_12_e_build_record_keeps_only_the_eight_reply_fields() -> None:
    """[DTRP-EC-12] [Tier A - Unit] A reply cannot forge an overrule or a binding field in its record."""
    cr = critic()
    forged = reply(overrule={"words": "fine"}, provider="forged", family="forged")
    candidate = persona_config().CriticCandidate("codex", None, "gpt-5-5", "openai")
    record = cr.build_record(
        forged,
        target="design",
        bound_sha="d" * 64,
        head_sha=SHA,
        candidate=candidate,
        profile="default",
        design_models=[],
        design_family=[],
        design_model_source="binding",
    )

    assert "overrule" not in record
    assert (record["provider"], record["family"]) == ("codex", "openai")
    assert {key: record[key] for key in reply()} == reply()


RECORD_CASES = [
    ("not-an-object", lambda r: [r], "record is not an object"),
    ("schema-two", lambda r: {**r, "schema_version": 2}, "schema_version is not 1"),
    ("schema-true", lambda r: {**r, "schema_version": True}, "schema_version is not 1"),
    (
        "schema-missing",
        lambda r: without(r, "schema_version"),
        "schema_version is not 1",
    ),
    ("other-target", lambda r: {**r, "target": "other"}, "target is not {target}"),
    (
        "reply-reason-first",
        lambda r: {**r, "position": "maybe", "provider": ""},
        "position 'maybe' is not valid",
    ),
    (
        "empty-objection",
        lambda r: {**r, "strongest_objection": ""},
        "strongest_objection is empty",
    ),
    (
        "design-model-text",
        lambda r: {**r, "design_model": "claude"},
        "field 'design_model' is missing or has the wrong type",
    ),
    (
        "design-model-item",
        lambda r: {**r, "design_model": [1]},
        "field 'design_model' is missing or has the wrong type",
    ),
    (
        "design-family-missing",
        lambda r: without(r, "design_family"),
        "field 'design_family' is missing or has the wrong type",
    ),
    ("overrule-permitted", lambda r: {**r, "overrule": {"words": "ok"}}, ""),
    ("valid", lambda r: r, ""),
]


@pytest.mark.parametrize("target", ["code", "design"])
@pytest.mark.parametrize(
    ("mutate", "expected"),
    [pytest.param(m, e, id=name) for name, m, e in RECORD_CASES],
)
def test_dtrp_ec_12_f_validate_record_returns_the_first_reason_or_an_empty_string(
    target: str, mutate: Any, expected: str
) -> None:
    """[DTRP-EC-12] [Tier A - Unit] validate_record rejects a record that fails the reply or the bindings."""
    cr = critic()
    probe = mutate(record_for(cr, target))

    assert cr.validate_record(probe, target) == expected.replace("{target}", target)


@pytest.mark.parametrize("target", ["code", "design"])
@pytest.mark.parametrize(
    "name", ["provider", "profile", "model", "family", "head_sha", "bound"]
)
@pytest.mark.parametrize("damage", ["null", "empty", "missing"])
def test_dtrp_ec_12_f_validate_record_requires_every_binding_as_a_non_empty_string(
    target: str, name: str, damage: str
) -> None:
    """[DTRP-EC-12] [Tier A - Unit] validate_record names the binding field that is missing or empty."""
    cr = critic()
    field = (
        ("code_tree_sha" if target == "code" else "design_sha")
        if name == "bound"
        else name
    )
    record = record_for(cr, target)
    probe = (
        without(record, field)
        if damage == "missing"
        else {**record, field: None if damage == "null" else ""}
    )

    assert cr.validate_record(probe, target) == (
        f"field '{field}' is missing or has the wrong type"
    )


def test_dtrp_ec_12_g_design_families_come_from_the_hld_line_without_duplicates(
    tmp_path: Path,
) -> None:
    """[DTRP-EC-12] [Tier A - Unit] design_families reads the Design model line and drops unknown identifiers."""
    cr = critic()
    both = ds.feature_hld(design_model="claude-opus-5-5, claude-sonnet-5-5")
    mixed = ds.feature_hld(design_model="claude-opus-5-5, mystery-9, gpt-5-5")
    unknown = ds.feature_hld(design_model="mystery-9")

    assert cr.design_families(tmp_path, both) == (
        ["claude-opus-5-5", "claude-sonnet-5-5"],
        ["anthropic"],
        "hld",
    )
    assert cr.design_families(tmp_path, mixed) == (
        ["claude-opus-5-5", "mystery-9", "gpt-5-5"],
        ["anthropic", "openai"],
        "hld",
    )
    assert cr.design_families(tmp_path, unknown) == (["mystery-9"], [], "hld")


def test_dtrp_ec_12_h_design_families_fall_back_to_the_architect_binding(
    tmp_path: Path,
) -> None:
    """[DTRP-EC-12] [Tier A - Unit] Without a Design model line the resolved architect binding supplies the family."""
    cr = critic()
    binding = persona_config().resolve_persona("ai_architect_reviewer", tmp_path)

    assert cr.design_families(tmp_path, ds.feature_hld(design_model=None)) == (
        [binding.model_id],
        ["google"],
        "binding",
    )
