"""A routing glob never classifies a Rust file as a test path.

Scenario VINT-EC-18: the revert set, the existing-test lock and the test-path classifier agree
that a `.rs` source file listed under `test_routing.canonical_test_globs` stays production code.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import vint_support as support

registry = support.load_script_module("_stack_lifecycle_registry")
task_contract = support.load_script_module("task_contract")
proof_revert = support.load_script_module("proof_revert")

RUST_MANIFEST = ".agents/quality/rust-quality.json"
PYTHON_MANIFEST = ".agents/quality/python-quality.json"
RUST_GLOBS = ["crates/*/src/**/*.rs", "crates/*/tests/**/*.rs"]
PRICE_SOURCE = "crates/core/src/price.rs"
PRICE_TEST = "crates/core/tests/price_it.rs"
PRICE = (
    "pub fn price(qty: u32) -> u32 {\n    qty * 10\n}\n\n"
    "#[cfg(test)]\nmod tests {\n    use super::*;\n\n    #[test]\n"
    "    fn price_scales() {\n        assert_eq!(price(2), 20);\n    }\n}\n"
)
PRICE_IT = (
    "use core::price;\n\n#[test]\nfn price_is_ten_per_unit() {\n"
    "    assert_eq!(price(1), 10);\n}\n"
)
PRICING = (
    "pub fn base_price() -> u32 {\n    100\n}\n\n"
    "#[test]\nfn price_is_positive() {\n    assert!(base_price() > 0);\n}\n\n"
    "pub fn final_price() -> u32 {\n    base_price() + 5\n}\n"
)


def manifest(stack_globs: list[str]) -> str:
    return json.dumps({"test_routing": {"canonical_test_globs": stack_globs}})


def epic_repo(
    tmp_path: Path, base: dict[str, str], head: dict[str, str | None]
) -> tuple[Path, str]:
    """A repository whose merge base holds `base` and whose HEAD adds the epic's `head`."""
    repo = support.make_repo(tmp_path, base)
    merge_base = support.git(repo, "rev-parse", "HEAD")
    support.commit(repo, "Epic change", head)
    return repo, merge_base


def lock_entries(repo: Path, merge_base: str) -> list[tuple[str, str]]:
    found = task_contract.existing_test_modifications(repo, merge_base, "HEAD")
    return [(change.path, change.kind) for change in found]


def test_vint_ec_18_rust_source_matched_by_routing_glob_stays_production(
    tmp_path: Path,
) -> None:
    """[VINT-EC-18] [Tier C - Integration] A Rust source file matched by a configured test glob stays production code."""
    repo, merge_base = epic_repo(
        tmp_path,
        {
            RUST_MANIFEST: manifest(RUST_GLOBS),
            PRICE_SOURCE: PRICE,
            PRICE_TEST: PRICE_IT,
        },
        {
            PRICE_SOURCE: PRICE.replace("qty * 10", "qty * 12"),
            PRICE_TEST: PRICE_IT.replace("price(1), 10", "price(1), 12"),
        },
    )
    plan = proof_revert.compute_revert_set(repo, merge_base)
    assert PRICE_SOURCE in plan.revert_paths
    assert PRICE_TEST in plan.kept_paths
    assert PRICE_SOURCE not in plan.kept_paths
    assert PRICE_TEST not in plan.revert_paths
    assert lock_entries(repo, merge_base) == [(PRICE_TEST, "changed-lines")]


@pytest.mark.parametrize("path", ["checks/case_math.py", "checks/deep/case_math.py"])
def test_vint_ec_18_non_rust_path_matched_by_routing_glob_is_still_a_test_path(
    tmp_path: Path, path: str
) -> None:
    """[VINT-EC-18] [Tier A - Unit] Only a `.rs` path is exempt from the routing globs."""
    repo = support.make_repo(tmp_path, {PYTHON_MANIFEST: manifest(["checks/**/*.py"])})
    globs = registry.test_path_globs(repo)
    assert globs == ("checks/**/*.py",)
    assert registry.is_test_path(path, globs) is True
    assert registry.is_test_path(path) is False


@pytest.mark.parametrize(
    "globs", [(), ("crates/*/tests/**/*.rs",), ("crates/*/src/**/*.rs",)]
)
@pytest.mark.parametrize("path", [PRICE_TEST, "tests/api.rs"])
def test_vint_ec_18_rust_file_under_a_tests_directory_is_a_test_path(
    path: str, globs: tuple[str, ...]
) -> None:
    """[VINT-EC-18] [Tier A - Unit] The built-in rule still classifies a `.rs` file under `tests/`."""
    assert registry.is_test_path(path, globs) is True


@pytest.mark.parametrize(
    "path", [PRICE_SOURCE, "crates/core/src/deep/mod.rs", "src/lib.rs"]
)
def test_vint_ec_18_rust_source_is_not_a_test_path_with_or_without_globs(
    path: str,
) -> None:
    """[VINT-EC-18] [Tier A - Unit] A routing glob does not turn a `.rs` source file into a test path."""
    assert registry.is_test_path(path, ("**/*.rs", *RUST_GLOBS)) is False
    assert registry.is_test_path(path) is False


def test_vint_ec_18_unsplittable_rust_source_matched_by_routing_glob_is_locked_and_reverted(
    tmp_path: Path,
) -> None:
    """[VINT-EC-18] [Tier C - Integration] A source file whose test lines cannot be told apart is locked whole and reverted."""
    path = "crates/core/src/pricing.rs"
    repo, merge_base = epic_repo(
        tmp_path,
        {RUST_MANIFEST: manifest(RUST_GLOBS), path: PRICING},
        {path: PRICING.replace("+ 5", "+ 6")},
    )
    plan = proof_revert.compute_revert_set(repo, merge_base)
    assert plan.revert_paths == (path,)
    assert plan.kept_paths == ()
    assert lock_entries(repo, merge_base) == [(path, "changed-lines")]


def test_vint_ec_18_trailing_test_module_edit_in_a_matched_source_file_is_locked(
    tmp_path: Path,
) -> None:
    """[VINT-EC-18] [Tier C - Integration] A matched source file is compared by its trailing test module only."""
    repo, merge_base = epic_repo(
        tmp_path,
        {RUST_MANIFEST: manifest(RUST_GLOBS), PRICE_SOURCE: PRICE},
        {PRICE_SOURCE: PRICE.replace("(2), 20", "(2), 21")},
    )
    assert lock_entries(repo, merge_base) == [(PRICE_SOURCE, "changed-lines")]
