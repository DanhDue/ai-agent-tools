"""Tier A unit tests for `scripts/project_charter.py`, `design_risks.project_charter_module`, and `tests/pcb_support.py`."""

from __future__ import annotations

from pathlib import Path
from types import ModuleType

import dtrp_support
import pcb_support as ps
import pytest
import vint_support


@pytest.fixture(scope="module")
def task_contract() -> ModuleType:
    return vint_support.load_script_module("task_contract")


@pytest.fixture(scope="module")
def design_risks() -> ModuleType:
    return vint_support.load_script_module("design_risks")


def test_pcb_hp_01_a_charter_with_only_the_required_keys_takes_the_defaults() -> None:
    """[PCB-HP-01] [Tier A - Unit] A charter with only the required keys takes the defaults."""
    pc = ps.charter_module()
    charter = pc.parse_charter('{"schema_version": 1, "tier": "greenfield"}')
    assert charter.tier == "greenfield"
    assert charter.load_bearing_paths == ()
    assert charter.behaviour_doc_paths == ()
    assert charter.max_epics_awaiting_finish == 3
    assert (
        pc.summary(charter)
        == "charter: tier=greenfield load_bearing_paths=0 behaviour_doc_paths=0 max_epics_awaiting_finish=3"
    )
    assert pc.summary(None) == "charter: absent"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("not json", "charter is not valid JSON"),
        ("[]", "charter is not an object"),
        ("{}", "missing key 'schema_version'"),
        ('{"schema_version": 1}', "missing key 'tier'"),
        (
            '{"schema_version": 1, "tier": "oss", "load_bearing_path": []}',
            "unknown key 'load_bearing_path'",
        ),
        (
            '{"schema_version": 1, "tier": "oss", "z_extra": 1, "a_extra": 2}',
            "unknown key 'a_extra'",
        ),
        (
            '{"schema_version": true, "tier": "oss"}',
            "key 'schema_version' has the wrong type",
        ),
        (
            '{"schema_version": 1, "tier": 42}',
            "key 'tier' has the wrong type",
        ),
        (
            '{"schema_version": 1, "tier": "oss", "load_bearing_paths": "src/**"}',
            "key 'load_bearing_paths' has the wrong type",
        ),
        (
            '{"schema_version": 1, "tier": "oss", "load_bearing_paths": [123]}',
            "key 'load_bearing_paths' has the wrong type",
        ),
        (
            '{"schema_version": 1, "tier": "oss", "behaviour_doc_paths": "skills/**"}',
            "key 'behaviour_doc_paths' has the wrong type",
        ),
        (
            '{"schema_version": 1, "tier": "oss", "max_epics_awaiting_finish": true}',
            "key 'max_epics_awaiting_finish' has the wrong type",
        ),
        ('{"schema_version": 2, "tier": "oss"}', "schema_version must be 1"),
        (
            '{"schema_version": 1, "tier": "prod"}',
            "tier 'prod' is not one of revival, greenfield, oss, client-production",
        ),
        (
            '{"schema_version": 1, "tier": "oss", "max_epics_awaiting_finish": 0}',
            "max_epics_awaiting_finish must be at least 1",
        ),
        (
            '{"schema_version": 1, "tier": "oss", "load_bearing_paths": [""]}',
            "'load_bearing_paths' holds an empty glob",
        ),
        (
            '{"schema_version": 1, "tier": "oss", "behaviour_doc_paths": [""]}',
            "'behaviour_doc_paths' holds an empty glob",
        ),
        (
            '{"schema_version": 1, "tier": "oss", "load_bearing_paths": ["/root/**"]}',
            "'load_bearing_paths' holds an absolute glob: /root/**",
        ),
        (
            '{"schema_version": 1, "tier": "oss", "behaviour_doc_paths": ["/etc/**"]}',
            "'behaviour_doc_paths' holds an absolute glob: /etc/**",
        ),
    ],
)
def test_pcb_ec_01_each_invalid_charter_is_rejected_with_one_message(
    text: str, message: str
) -> None:
    """[PCB-EC-01] [Tier A - Unit] Each invalid charter is rejected with one message."""
    pc = ps.charter_module()
    with pytest.raises(pc.CharterError) as exc_info:
        pc.parse_charter(text)
    assert str(exc_info.value) == message


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("src/pay/ledger.py", True),
        ("src/pay/a/b.py", True),
        ("scripts/verify.sh", True),
        ("db/x.sql", True),
        ("x.sql", True),
        (".agents/config/charter.json", True),
        ("src/payments.py", False),
        ("scripts/verify.sh.bak", False),
        ("docs/guide.md", False),
    ],
)
def test_pcb_ec_02_load_bearing_matching_follows_the_glob_dialect_and_always_includes_the_charter_file(
    path: str, expected: bool
) -> None:
    """[PCB-EC-02] [Tier A - Unit] Load-bearing matching follows the glob dialect and always includes the charter file."""
    pc = ps.charter_module()
    charter = pc.parse_charter(
        ps.charter_text(
            load_bearing_paths=["src/pay/**", "scripts/verify.sh", "**/*.sql"]
        )
    )
    assert pc.is_load_bearing(path, charter) is expected
    assert pc.is_load_bearing(path, None) is False


@pytest.mark.parametrize(
    ("path", "expected_with_charter", "expected_without_charter"),
    [
        ("src/a.py", True, True),
        ("skills/x/SKILL.md", True, False),
        ("skills/x/references/y.md", True, False),
        ("requirements.txt", True, False),
        ("docs/guide.md", False, False),
        ("CHANGELOG.md", False, False),
        ("skills/x/SKILL.vi.md", False, False),
        (".devtool/epic/x/a.py", False, False),
        ("tests/test_a.py", False, False),
        ("notes.txt", False, False),
    ],
)
def test_pcb_ec_03_the_production_classifier_separates_code_declared_documents_and_plain_documents(
    path: str, expected_with_charter: bool, expected_without_charter: bool
) -> None:
    """[PCB-EC-03] [Tier A - Unit] The production classifier separates code, declared documents and plain documents."""
    pc = ps.charter_module()
    charter = pc.parse_charter(
        ps.charter_text(behaviour_doc_paths=["skills/**/*.md", "requirements.txt"])
    )

    def is_test(candidate: str) -> bool:
        return candidate == "tests/test_a.py"

    assert pc.is_production_path(path, charter, is_test) is expected_with_charter
    assert pc.is_production_path(path, None, is_test) is expected_without_charter


@pytest.mark.parametrize(
    ("entries", "with_charter", "expected"),
    [
        ([("**/*.json", False)], True, "hooks.json"),
        ([("src/*", False)], True, None),
        ([("./src/pay/ledger.py", False)], True, "src/pay/ledger.py"),
        ([("src/pay/refund.py", True)], True, "src/pay/refund.py"),
        ([("src/pay/", False)], True, "src/pay/ledger.py"),
        ([("src/pay", False)], True, "src/pay/ledger.py"),
        ([(".agents/config/charter.json", False)], True, ".agents/config/charter.json"),
        ([("src/pay/**", False), ("hooks.json", False)], True, "hooks.json"),
        ([("**/*.json", False)], False, None),
    ],
)
def test_pcb_ec_11_an_allowed_files_glob_is_resolved_with_the_matcher_that_enforces_it(
    entries: list[tuple[str, bool]], with_charter: bool, expected: str | None
) -> None:
    """[PCB-EC-11] [Tier A - Unit] An Allowed files glob is resolved with the matcher that enforces it."""
    pc = ps.charter_module()
    tracked = ["hooks.json", "src/pay/ledger.py"]
    charter = (
        pc.parse_charter(
            ps.charter_text(load_bearing_paths=["hooks.json", "src/pay/**"])
        )
        if with_charter
        else None
    )
    assert pc.first_load_bearing(entries, tracked, charter) == expected


@pytest.mark.parametrize(
    ("pattern", "path"),
    [
        ("**/*.json", "hooks.json"),
        ("**/*.json", "a/b/hooks.json"),
        ("**/*.json", "hooks.json.bak"),
        ("src/**", "src/pay/ledger.py"),
        ("src/**", "src/payments.py"),
        ("src/pay/**", "src/payments.py"),
        ("src/*", "src/pay/ledger.py"),
        ("src/*", "src/calc.py"),
        ("skills/**/*.md", "skills/demo/SKILL.md"),
        ("skills/**/*.md", "skills/a/b/c.md"),
        ("skills/**/*.md", "skills/demo/SKILL.txt"),
        ("a/b?.py", "a/b1.py"),
        ("a/b?.py", "a/b/.py"),
        ("scripts/verify.sh", "scripts/verify.sh"),
        ("scripts/verify.sh", "scripts/verifyXsh"),
        ("dir/file[1].txt", "dir/file[1].txt"),
    ],
)
def test_pcb_ar_08_the_charter_modules_glob_matcher_equals_the_task_contract_matcher(
    task_contract: ModuleType, pattern: str, path: str
) -> None:
    """[PCB-AR-08] [Tier A - Unit] The charter module's glob matcher equals the task-contract matcher."""
    pc = ps.charter_module()
    assert pc.path_matches(pattern, path) is task_contract.path_matches(pattern, path)


def test_pcb_load_charter_from_working_tree(tmp_path: Path) -> None:
    """Working-tree `load_charter` distinguishes absent, valid, and invalid charters."""
    pc = ps.charter_module()
    assert pc.load_charter(tmp_path) is None

    charter_file = tmp_path / pc.CHARTER_PATH
    charter_file.parent.mkdir(parents=True, exist_ok=True)
    charter_file.write_text(ps.charter_text(), encoding="utf-8")
    loaded = pc.load_charter(tmp_path)
    assert loaded is not None
    assert loaded.tier == "oss"

    charter_file.write_text("not json", encoding="utf-8")
    with pytest.raises(pc.CharterError, match="charter is not valid JSON"):
        pc.load_charter(tmp_path)


def test_pcb_design_risks_project_charter_module(design_risks: ModuleType) -> None:
    """`design_risks.project_charter_module()` loads and caches `scripts/project_charter.py`."""
    mod = design_risks.project_charter_module()
    assert mod is design_risks.project_charter_module()
    assert mod.CHARTER_PATH == ".agents/config/charter.json"
    assert mod.summary(None) == "charter: absent"


def test_pcb_fixtures_stay_inside_tmp_path(tmp_path: Path) -> None:
    """Live-store sentinel: `queue_repo` and its `.devtool/state` resolve inside `tmp_path`."""
    repo = ps.queue_repo(tmp_path)
    resolved_tmp = tmp_path.resolve()
    resolved_repo = repo.resolve()
    state_dir = (repo / ".devtool" / "state").resolve()
    assert resolved_repo.is_relative_to(resolved_tmp)
    assert state_dir.is_dir()
    assert state_dir.is_relative_to(resolved_tmp)
    full_auto = dtrp_support.full_auto_module()
    assert full_auto.resolve_primary_repo_root(repo).resolve() == resolved_repo
