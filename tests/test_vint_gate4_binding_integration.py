"""Gate 4 certification and rebind bound to the proof receipt, and the `verification_integrity` switch."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import vint_support as support

vpr = support.load_script_module("verify_polyglot_registry")
validator = support.load_script_module("validate_quality_contract")

CALC = "def add(a, b):\n    return a + b\n"
REVIEW_PATH = ".devtool/epic/demo/review_results.md"
GATE4_PATH = "build/quality/gate4_receipt.json"
PROVIDER = {
    "id": "python-core",
    "skill": "d3nexus:python-quality-check",
    "required": True,
    "profiles": ["pr", "epic"],
}
# entry point -> (command line flag, result key that tells it succeeded, status when refused)
ENTRIES = {
    "mark": ("--mark-gate4-complete", "gate4_complete", "FAIL"),
    "rebind": ("--rebind-if-code-unchanged", "rebound", "REBIND_INELIGIBLE"),
}
BOTH_ENTRIES = pytest.mark.parametrize("entry", list(ENTRIES))


def registry_text(mode: str | None = None) -> str:
    data: dict[str, Any] = {"schema_version": 1, "providers": [dict(PROVIDER)]}
    if mode is not None:
        data["verification_integrity"] = mode
    return json.dumps(data, indent=2) + "\n"


def make_gate4_repo(
    tmp_path: Path, name: str = "repo", mode: str | None = None
) -> Path:
    """`<tmp_path>/<name>/repo` on branch `epic/demo`: `main` plus one commit that changes `src/calc.py`."""
    (tmp_path / name).mkdir()
    repo = support.make_repo(
        tmp_path / name,
        {"src/calc.py": CALC, support.REGISTRY_PATH: registry_text(mode)},
    )
    support.git(repo, "checkout", "-q", "-b", "epic/demo")
    support.commit(repo, "[DEMO] Change calc", {"src/calc.py": CALC + "# changed\n"})
    return repo


def write_gate4_receipt(repo: Path, *, complete: bool) -> None:
    """A PASS epic receipt for HEAD; `complete` stands for one an earlier release certified."""
    head = support.git(repo, "rev-parse", "HEAD")
    receipt: dict[str, Any] = {
        "status": "PASS",
        "profile": "epic",
        "repository_sha": head,
        "base_ref": "main",
        "base_sha": support.git(repo, "rev-parse", "main"),
        "merge_base_sha": support.git(repo, "merge-base", "main", "HEAD"),
        "code_tree_sha": vpr.compute_code_tree_fingerprint(repo),
    }
    if complete:
        receipt.update(gate4_complete=True, verified_code_sha=head)
    support.write_files(repo, {GATE4_PATH: json.dumps(receipt, indent=2) + "\n"})


def arrange(repo: Path, entry: str) -> None:
    """Leave `repo` ready for `entry`: a PASS receipt at HEAD, or a certified one and a metadata-only commit."""
    if entry == "mark":
        write_gate4_receipt(repo, complete=False)
        return
    write_gate4_receipt(repo, complete=True)
    support.commit(repo, "Record the review", {REVIEW_PATH: "# Review\n"})


def run_entry(repo: Path, entry: str) -> tuple[int, dict[str, Any]]:
    flag = ENTRIES[entry][0]
    done = support.run_script(
        "verify_polyglot_registry", flag, "--base-ref", "main", cwd=repo
    )
    return done.returncode, json.loads(done.stdout)


def gate4_receipt(repo: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((repo / GATE4_PATH).read_text(encoding="utf-8"))
    return data


def proof_text(repo: Path, text: str) -> None:
    support.write_files(repo, {support.RECEIPT_PATH: text})


def tamper_proof(repo: Path, **changes: object) -> None:
    path = repo / support.RECEIPT_PATH
    receipt = json.loads(path.read_text(encoding="utf-8"))
    receipt.update(changes)
    path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


def assert_refused(
    repo: Path, entry: str, outcome: tuple[int, dict[str, Any]], before: bytes
) -> dict[str, Any]:
    code, payload = outcome
    _, key, status = ENTRIES[entry]
    assert code == 1
    assert payload["status"] == status
    assert payload[key] is False
    assert (repo / GATE4_PATH).read_bytes() == before
    return payload


def test_vint_hp_05_certification_accepts_a_proof_bound_to_the_same_code_tree(
    tmp_path: Path,
) -> None:
    """[VINT-HP-05] [Tier C - Integration] Gate 4 certification accepts a proof receipt bound to the same code tree."""
    repo = make_gate4_repo(tmp_path)
    arrange(repo, "mark")
    support.write_proof_receipt(repo)

    code, payload = run_entry(repo, "mark")

    assert code == 0
    assert payload["gate4_complete"] is True
    assert gate4_receipt(repo)["gate4_complete"] is True

    copy = make_gate4_repo(tmp_path, name="copy")
    arrange(copy, "mark")
    assert not (copy / support.RECEIPT_PATH).exists()
    unbound = vpr.mark_gate4_complete_on_receipt(copy, base_ref="main")
    assert unbound["gate4_complete"] is True


@BOTH_ENTRIES
def test_vint_hp_05_the_functions_require_a_proof_only_when_asked(
    tmp_path: Path, entry: str
) -> None:
    """[VINT-HP-05] [Tier C - Integration] Both functions leave the proof receipt out unless require_negative_proof is true."""
    repo = make_gate4_repo(tmp_path)
    arrange(repo, entry)
    before = (repo / GATE4_PATH).read_bytes()
    function = {
        "mark": vpr.mark_gate4_complete_on_receipt,
        "rebind": vpr.rebind_gate4_receipt_if_code_unchanged,
    }[entry]

    asked = function(repo, base_ref="main", require_negative_proof=True)

    assert asked["reason"] == "negative_proof_missing"
    assert (repo / GATE4_PATH).read_bytes() == before
    default = function(repo, base_ref="main")
    assert default["status"] == "PASS"
    assert default[ENTRIES[entry][1]] is True


def test_vint_st_01_code_change_after_proof_invalidates_receipt(
    tmp_path: Path,
) -> None:
    """[VINT-ST-01] [Tier C - Integration] A code change after the proof invalidates the receipt."""
    repo = make_gate4_repo(tmp_path)
    support.write_proof_receipt(repo)
    proof_tree = json.loads((repo / support.RECEIPT_PATH).read_text("utf-8"))[
        "code_tree_sha"
    ]
    support.commit(
        repo, "[DEMO] Change calc again", {"src/calc.py": CALC + "# again\n"}
    )
    arrange(repo, "mark")
    before = (repo / GATE4_PATH).read_bytes()

    outcome = run_entry(repo, "mark")

    payload = assert_refused(repo, "mark", outcome, before)
    head_tree = vpr.compute_code_tree_fingerprint(repo)
    assert payload["reason"] == (
        f"negative_proof_stale: receipt={proof_tree} head={head_tree}"
    )
    assert gate4_receipt(repo).get("gate4_complete") is not True


@BOTH_ENTRIES
@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        (
            {"code_tree_sha": "0" * 64},
            "negative_proof_stale: receipt=" + "0" * 64 + " head={head}",
        ),
        ({"status": "FAIL"}, "negative_proof_status_FAIL"),
        ({"status": "BLOCKED"}, "negative_proof_status_BLOCKED"),
    ],
    ids=["stale", "fail", "blocked"],
)
def test_vint_st_01_a_stale_or_unsuccessful_proof_refuses_both_entry_points(
    tmp_path: Path, entry: str, changes: dict[str, object], reason: str
) -> None:
    """[VINT-ST-01] [Tier C - Integration] A proof bound to another tree, or one that did not pass, refuses certification and rebind."""
    repo = make_gate4_repo(tmp_path)
    arrange(repo, entry)
    support.write_proof_receipt(repo)
    tamper_proof(repo, **changes)
    before = (repo / GATE4_PATH).read_bytes()

    outcome = run_entry(repo, entry)

    payload = assert_refused(repo, entry, outcome, before)
    assert payload["reason"] == reason.format(
        head=vpr.compute_code_tree_fingerprint(repo)
    )


@BOTH_ENTRIES
@pytest.mark.parametrize(
    "content",
    [None, "{not json", "[1, 2]", '"PASS"'],
    ids=["absent", "corrupt", "not-an-object", "string"],
)
def test_vint_fr_08_a_corrupt_or_absent_proof_receipt_is_treated_as_absent(
    tmp_path: Path, entry: str, content: str | None
) -> None:
    """[VINT-FR-08] [Tier C - Integration] A corrupt receipt is treated as absent."""
    repo = make_gate4_repo(tmp_path)
    arrange(repo, entry)
    if content is not None:
        proof_text(repo, content)
    before = (repo / GATE4_PATH).read_bytes()

    outcome = run_entry(repo, entry)

    payload = assert_refused(repo, entry, outcome, before)
    assert payload["reason"] == "negative_proof_missing"


@pytest.mark.parametrize(
    ("mode", "expected", "invalid"),
    [(None, "enforce", False), ("report", "report", False), ("audit", "enforce", True)],
    ids=["absent", "report", "audit"],
)
def test_vint_fr_10_the_integrity_mode_is_validated_and_defaults_to_enforce(
    tmp_path: Path, mode: str | None, expected: str, invalid: bool
) -> None:
    """[VINT-FR-10] [Tier C - Integration] The integrity mode is validated and defaults to enforce."""
    support.write_files(tmp_path, {support.REGISTRY_PATH: registry_text(mode)})
    data = json.loads((tmp_path / support.REGISTRY_PATH).read_text("utf-8"))

    checked = validator.validate_registry(
        data, "epic", available_skills={PROVIDER["skill"]}
    )

    assert vpr.read_integrity_mode(tmp_path) == expected
    codes = [
        finding["code"]
        for finding in checked["findings"]
        if finding.get("field") == "verification_integrity"
    ]
    assert codes == (["invalid_verification_integrity"] if invalid else [])
    assert checked["status"] == ("BLOCKED" if invalid else "PASS")


@pytest.mark.parametrize(
    "content",
    [
        None,
        "{not json",
        '["report"]',
        '{"verification_integrity": "Report"}',
        '{"verification_integrity": ["report"]}',
        '{"verification_integrity": null}',
    ],
    ids=["absent", "corrupt", "not-an-object", "wrong-case", "list", "null"],
)
def test_vint_fr_10_an_unreadable_or_foreign_registry_means_enforce(
    tmp_path: Path, content: str | None
) -> None:
    """[VINT-FR-10] [Tier A - Unit] Only the exact value report relaxes the mode."""
    if content is not None:
        support.write_files(tmp_path, {support.REGISTRY_PATH: content})

    assert vpr.read_integrity_mode(tmp_path) == "enforce"


def test_vint_fr_11_a_certified_receipt_cannot_be_rebound_without_a_proof(
    tmp_path: Path,
) -> None:
    """[VINT-FR-11] [Tier C - Integration] A certified receipt cannot be rebound without a proof."""
    repo = make_gate4_repo(tmp_path)
    arrange(repo, "rebind")
    certified_sha = gate4_receipt(repo)["repository_sha"]
    head = support.git(repo, "rev-parse", "HEAD")
    assert certified_sha != head
    before = (repo / GATE4_PATH).read_bytes()

    refused = assert_refused(repo, "rebind", run_entry(repo, "rebind"), before)

    assert refused["reason"] == "negative_proof_missing"
    assert gate4_receipt(repo)["repository_sha"] == certified_sha

    support.write_proof_receipt(repo)
    code, payload = run_entry(repo, "rebind")

    assert code == 0
    assert payload["rebound"] is True
    assert gate4_receipt(repo)["repository_sha"] == head
    assert gate4_receipt(repo)["rebound_from_sha"] == certified_sha


@BOTH_ENTRIES
@pytest.mark.parametrize(
    "content",
    [None, "{not json"],
    ids=["absent", "corrupt"],
)
def test_vint_fr_11_report_mode_certifies_and_rebinds_without_reading_the_proof(
    tmp_path: Path, entry: str, content: str | None
) -> None:
    """[VINT-FR-11] [Tier C - Integration] In report mode neither entry point reads the proof receipt."""
    repo = make_gate4_repo(tmp_path, mode="report")
    arrange(repo, entry)
    if content is not None:
        proof_text(repo, content)

    code, payload = run_entry(repo, entry)

    assert code == 0
    assert payload["status"] == "PASS"
    assert payload[ENTRIES[entry][1]] is True
