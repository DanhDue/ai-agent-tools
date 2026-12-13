"""Revert set and restore adapters of the verification proof, on real git repositories.

Every repository lives in `tmp_path`. The Rust adapter tests work on text and git only: they
replace `STATE_PROBES` with an empty mapping, and the probe tests put a stub `cargo` on PATH.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

import pytest

import vint_support as support

CARGO = '[package]\nname = "demo"\nversion = "0.1.0"\nedition = "2021"\n'
BASE_FN = "pub fn compute(x: u32) -> u32 {\n    x + 1\n}\n"
HEAD_FN = "pub fn compute(x: u32) -> u32 {\n    x * 2\n}\n"
BASE_TESTS = "#[cfg(test)]\nmod tests {\n    #[test]\n    fn increments() {}\n}\n"
HEAD_TESTS = (
    "#[cfg(test)]\nmod tests {\n    use super::*;\n\n    #[test]\n"
    "    fn doubles() {\n        assert_eq!(compute(2), 4);\n    }\n}\n"
)
HEAD_WITH_TESTS = HEAD_FN + "\n" + HEAD_TESTS
TEST_IN_THE_MIDDLE = "pub fn a() {}\n\n#[cfg(test)]\nfn helper() {}\n\npub fn b() {}\n"


@dataclass(frozen=True)
class Reverted:
    plan: Any
    outcome: Any
    worktree: Path

    def text(self, path: str) -> str:
        return (self.worktree / path).read_text(encoding="utf-8")


def proof_module() -> Any:
    return support.load_script_module("proof_revert")


def epic_repo(
    tmp_path: Path, base: Mapping[str, str], head: Mapping[str, str | None]
) -> tuple[Path, str]:
    """A repository whose merge base holds `base` and whose HEAD adds the epic's `head`."""
    repo = support.make_repo(tmp_path, base)
    merge_base = support.git(repo, "rev-parse", "HEAD")
    support.commit(repo, "Epic change", head)
    return repo, merge_base


def detached_worktree(tmp_path: Path, repo: Path) -> Path:
    worktree = tmp_path / "proof"
    support.git(repo, "worktree", "add", "-q", "--detach", str(worktree), "HEAD")
    return worktree


def revert(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    base: Mapping[str, str],
    head: Mapping[str, str | None],
) -> Reverted:
    """Compute the revert set and apply it in a detached worktree, without any probe."""
    repo, merge_base = epic_repo(tmp_path, base, head)
    proof = proof_module()
    monkeypatch.setattr(proof, "STATE_PROBES", {})
    plan = proof.compute_revert_set(repo, merge_base)
    worktree = detached_worktree(tmp_path, repo)
    return Reverted(plan, proof.apply_revert(worktree, plan), worktree)


def stub_cargo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, exit_code: int, lines: int
) -> Path:
    """Put a `cargo` first on PATH that logs its arguments; returns the log file."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "cargo-args.txt"
    script = bin_dir / "cargo"
    script.write_text(
        f'#!/bin/sh\necho "$@" > "{log}"\n'
        + "".join(f'echo "line {n}"\n' for n in range(1, lines + 1))
        + f"exit {exit_code}\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return log


def test_vint_hp_07_rust_adapter_keeps_inline_tests_and_module_wiring(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[VINT-HP-07] [Tier C - Integration] The Rust adapter keeps inline tests and the module wiring they need."""
    discount = "pub fn apply(price: u32) -> u32 {\n    price - 1\n}\n\n" + HEAD_TESTS
    result = revert(
        tmp_path,
        monkeypatch,
        {"Cargo.toml": CARGO, "src/lib.rs": "pub mod cart;\n", "src/cart.rs": BASE_FN},
        {
            "src/lib.rs": "pub mod cart;\npub mod discount;\n",
            "src/discount.rs": discount,
        },
    )
    assert result.text("src/lib.rs") == "pub mod cart;\n" + "pub mod discount;\n"
    assert HEAD_TESTS in result.text("src/discount.rs")
    assert "pub fn apply" not in result.text("src/discount.rs")
    assert result.outcome.unsplittable == ()


def test_vint_ec_04_manifests_stay_at_head_while_source_reverts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[VINT-EC-04] [Tier C - Integration] Manifests stay at HEAD while source returns to the merge base."""
    base = {
        "requirements.txt": "pytest\n",
        "pyproject.toml": '[project]\nname = "calc"\n',
        "src/calc.py": "def add(a, b):\n    return a + b\n",
        "tests/test_calc.py": "def test_add():\n    assert True\n",
    }
    head = {
        "requirements.txt": "pytest\nhypothesis\n",
        "pyproject.toml": '[project]\nname = "calc"\nversion = "2"\n',
        "src/calc.py": "def add(a, b):\n    return b + a\n",
        "tests/test_calc.py": "def test_add():\n    assert 1 + 1 == 2\n",
    }
    result = revert(tmp_path, monkeypatch, base, head)
    assert result.plan.revert_paths == ("src/calc.py",)
    expected = {**head, "src/calc.py": base["src/calc.py"]}
    assert {path: result.text(path) for path in expected} == expected


@pytest.mark.parametrize(
    "configured", [True, False], ids=["configured", "unconfigured"]
)
def test_vint_ec_16_configured_test_glob_keeps_file_out_of_revert_set(
    tmp_path: Path, configured: bool
) -> None:
    """[VINT-EC-16] [Tier C - Integration] A configured test glob keeps a file out of the revert set."""
    manifest = '{"test_routing": {"canonical_test_globs": ["checks/**/*.py"]}}\n'
    base = {"checks/case_math.py": "CASES = 1\n", "src/calc.py": "ONE = 1\n"}
    if configured:
        base[".agents/quality/python-quality.json"] = manifest
    repo, merge_base = epic_repo(
        tmp_path,
        base,
        {"checks/case_math.py": "CASES = 2\n", "src/calc.py": "ONE = 2\n"},
    )
    plan = proof_module().compute_revert_set(repo, merge_base)
    assert ("checks/case_math.py" in plan.kept_paths) is configured
    assert plan.revert_paths == (
        ("src/calc.py",) if configured else ("checks/case_math.py", "src/calc.py")
    )


def test_vint_fr_09_unsplittable_rust_file_reverted_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[VINT-FR-09] [Tier C - Integration] An unsplittable Rust file is reverted whole."""
    base = "pub fn price() -> u32 {\n    1\n}\n"
    head = (
        "pub fn price() -> u32 {\n    2\n}\n\n#[cfg(test)]\nfn discount() -> u32 {\n"
        "    3\n}\n\npub fn total() -> u32 {\n    price()\n}\n"
    )
    result = revert(
        tmp_path,
        monkeypatch,
        {"Cargo.toml": CARGO, "src/pricing.rs": base},
        {"src/pricing.rs": head},
    )
    assert (result.worktree / "src/pricing.rs").read_bytes() == base.encode()
    assert result.outcome.unsplittable == ("src/pricing.rs",)


def test_vint_ec_04_changed_paths_cover_both_sides_of_a_rename_and_lifecycle_paths_stay(
    tmp_path: Path,
) -> None:
    """[VINT-EC-04] [Tier C - Integration] A rename reverts both sides; .devtool, .agents and manifests are kept."""
    body = "".join(f"def step_{n}():\n    return {n}\n\n" for n in range(6))
    repo, merge_base = epic_repo(
        tmp_path,
        {
            "src/old_name.py": body,
            ".devtool/features/task_01.md": "todo\n",
            ".agents/quality/python-quality.json": "{}\n",
            "Cargo.toml": CARGO,
        },
        {
            "src/old_name.py": None,
            "src/new_name.py": body,
            ".devtool/features/task_01.md": "done\n",
            ".agents/quality/python-quality.json": '{"note": 1}\n',
            "Cargo.toml": CARGO + "# changed\n",
        },
    )
    plan = proof_module().compute_revert_set(repo, merge_base)
    assert plan.merge_base == merge_base
    assert plan.revert_paths == ("src/new_name.py", "src/old_name.py")
    assert plan.kept_paths == (
        ".agents/quality/python-quality.json",
        ".devtool/features/task_01.md",
        "Cargo.toml",
    )


def test_vint_ec_04_compute_revert_set_diffs_against_the_given_head(
    tmp_path: Path,
) -> None:
    """[VINT-EC-04] [Tier C - Integration] The head argument bounds the changed paths; it defaults to HEAD."""
    repo, merge_base = epic_repo(
        tmp_path,
        {"src/a.py": "A = 0\n", "src/b.py": "B = 0\n"},
        {"src/a.py": "A = 1\n"},
    )
    first = support.git(repo, "rev-parse", "HEAD")
    support.commit(repo, "More", {"src/b.py": "B = 1\n"})
    proof = proof_module()
    assert proof.compute_revert_set(repo, merge_base, first).revert_paths == (
        "src/a.py",
    )
    assert proof.compute_revert_set(repo, merge_base).revert_paths == (
        "src/a.py",
        "src/b.py",
    )


def test_vint_ec_04_default_adapter_restores_existing_paths_and_removes_added_ones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[VINT-EC-04] [Tier C - Integration] Existing paths return to the merge base; added files go, with their empty directories."""
    base = {
        "src/calc.py": "ONE = 1\n",
        "src/gone.py": "GONE = 1\n",
        "src/shared/keep.py": "KEEP = 1\n",
    }
    result = revert(
        tmp_path,
        monkeypatch,
        base,
        {
            "src/calc.py": "ONE = 2\n",
            "src/gone.py": None,
            "src/shared/added.py": "ADDED = 1\n",
            "src/feature/deep/new.py": "NEW = 1\n",
        },
    )
    assert result.text("src/calc.py") == base["src/calc.py"]
    assert result.text("src/gone.py") == base["src/gone.py"]
    assert not (result.worktree / "src/shared/added.py").exists()
    assert (result.worktree / "src/shared/keep.py").is_file()
    assert not (result.worktree / "src/feature").exists()
    assert result.outcome.probe_failures == {}


def test_vint_default_adapter_restores_a_path_with_glob_characters_by_its_literal_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A reverted name that reads as a glob restores that file alone; the kept manifest it matches stays at HEAD."""
    result = revert(
        tmp_path,
        monkeypatch,
        {"[pq]yproject.toml": "base\n", "pyproject.toml": "base\n"},
        {"[pq]yproject.toml": "head\n", "pyproject.toml": "head\n"},
    )
    assert result.plan.revert_paths == ("[pq]yproject.toml",)
    assert result.plan.kept_paths == ("pyproject.toml",)
    assert result.text("[pq]yproject.toml") == "base\n"
    assert result.text("pyproject.toml") == "head\n"


@pytest.mark.parametrize(
    ("base_text", "expected"),
    [
        pytest.param(
            BASE_FN + "\n\n", BASE_FN + "\n" + HEAD_TESTS, id="base-without-tests"
        ),
        pytest.param(
            BASE_FN + "\n" + BASE_TESTS,
            BASE_FN + "\n" + HEAD_TESTS,
            id="base-with-trailing-tests",
        ),
        pytest.param("", HEAD_TESTS, id="empty-base"),
    ],
)
def test_vint_hp_07_modified_file_gets_base_production_then_head_tests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, base_text: str, expected: str
) -> None:
    """[VINT-HP-07] [Tier C - Integration] A modified file becomes the base production part, one blank line and the head test module."""
    result = revert(
        tmp_path,
        monkeypatch,
        {"Cargo.toml": CARGO, "src/calc.rs": base_text},
        {"src/calc.rs": HEAD_WITH_TESTS},
    )
    assert result.text("src/calc.rs") == expected
    assert result.outcome.unsplittable == ()


def test_vint_hp_07_modified_file_without_head_tests_is_restored_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[VINT-HP-07] [Tier C - Integration] A head file without tests takes the default adapter, even when the base has tests."""
    base = BASE_FN + "\n" + BASE_TESTS
    result = revert(
        tmp_path,
        monkeypatch,
        {"Cargo.toml": CARGO, "src/calc.rs": base},
        {"src/calc.rs": HEAD_FN},
    )
    assert result.text("src/calc.rs") == base
    assert result.outcome.unsplittable == ()


@pytest.mark.parametrize(
    ("path", "source", "expected", "unsplittable"),
    [
        pytest.param(
            "src/extra.rs", HEAD_WITH_TESTS, HEAD_TESTS, False, id="tests-kept"
        ),
        pytest.param("src/extra.rs", HEAD_FN, None, False, id="no-tests-removed"),
        pytest.param(
            "src/extra.rs", TEST_IN_THE_MIDDLE, None, True, id="unsplittable-removed"
        ),
        pytest.param(
            "src/lib.rs", HEAD_WITH_TESTS, HEAD_TESTS, False, id="root-with-tests"
        ),
        pytest.param("src/lib.rs", HEAD_FN, "", False, id="lib-root-left-empty"),
        pytest.param("src/main.rs", HEAD_FN, "", False, id="main-root-left-empty"),
        pytest.param(
            "crates/core/src/lib.rs", HEAD_FN, "", False, id="nested-root-left-empty"
        ),
        pytest.param(
            "src/lib.rs",
            TEST_IN_THE_MIDDLE,
            "",
            True,
            id="unsplittable-root-left-empty",
        ),
        pytest.param(
            "tools/src/lib.rs", HEAD_FN, None, False, id="no-manifest-no-root"
        ),
    ],
)
def test_vint_hp_07_added_file_keeps_only_its_test_module_and_crate_roots_survive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    path: str,
    source: str,
    expected: str | None,
    unsplittable: bool,
) -> None:
    """[VINT-HP-07] [Tier C - Integration] An added file keeps its trailing test module; a crate root is never removed."""
    result = revert(
        tmp_path,
        monkeypatch,
        {"Cargo.toml": CARGO, "crates/core/Cargo.toml": CARGO, "README.md": "demo\n"},
        {path: source},
    )
    if expected is None:
        assert not (result.worktree / path).exists()
    else:
        assert result.text(path) == expected
    assert result.outcome.unsplittable == ((path,) if unsplittable else ())


@pytest.mark.parametrize(
    ("base", "head"),
    [
        pytest.param("pub fn a() {}\n", TEST_IN_THE_MIDDLE, id="head-unsplittable"),
        pytest.param(TEST_IN_THE_MIDDLE, HEAD_WITH_TESTS, id="base-unsplittable"),
    ],
)
def test_vint_fr_09_modified_file_is_reverted_whole_when_either_side_cannot_be_split(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, base: str, head: str
) -> None:
    """[VINT-FR-09] [Tier C - Integration] A file that cannot be split on either side returns whole to the merge base."""
    result = revert(
        tmp_path,
        monkeypatch,
        {"Cargo.toml": CARGO, "src/pricing.rs": base},
        {"src/pricing.rs": head},
    )
    assert (result.worktree / "src/pricing.rs").read_bytes() == base.encode()
    assert result.outcome.unsplittable == ("src/pricing.rs",)


@pytest.mark.parametrize(
    ("declaring", "child", "wired"),
    [
        pytest.param("src/lib.rs", "src/rules.rs", True, id="root-sibling-file"),
        pytest.param("src/lib.rs", "src/rules/mod.rs", True, id="root-sibling-mod-rs"),
        pytest.param(
            "src/engine.rs", "src/engine/rules.rs", True, id="module-file-child"
        ),
        pytest.param(
            "src/engine.rs", "src/engine/rules/mod.rs", True, id="module-file-mod-rs"
        ),
        pytest.param(
            "src/engine/mod.rs", "src/engine/rules.rs", True, id="mod-rs-child"
        ),
        pytest.param(
            "src/engine.rs", "src/rules.rs", False, id="module-file-wrong-directory"
        ),
        pytest.param(
            "src/lib.rs", "src/other/rules.rs", False, id="no-such-module-file"
        ),
    ],
)
def test_vint_hp_07_module_declaration_is_re_appended_only_when_its_file_is_kept(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    declaring: str,
    child: str,
    wired: bool,
) -> None:
    """[VINT-HP-07] [Tier C - Integration] A mod declaration comes back when the module file, resolved from the declaring file, is kept."""
    base_text = "pub fn run() {}\n"
    result = revert(
        tmp_path,
        monkeypatch,
        {"Cargo.toml": CARGO, declaring: base_text},
        {declaring: "pub(crate) mod rules;\n" + base_text, child: HEAD_WITH_TESTS},
    )
    assert result.text(declaring) == base_text + (
        "pub(crate) mod rules;\n" if wired else ""
    )
    assert result.text(child) == HEAD_TESTS


def test_vint_hp_07_added_file_keeps_the_declarations_of_children_that_are_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[VINT-HP-07] [Tier C - Integration] An added file is reduced to its kept mod declarations and its test module."""
    discount = "mod rates;\n\npub fn price() -> u32 {\n    1\n}\n\n" + HEAD_TESTS
    result = revert(
        tmp_path,
        monkeypatch,
        {"Cargo.toml": CARGO, "src/lib.rs": "pub fn run() {}\n"},
        {
            "src/lib.rs": "pub mod discount;\npub fn run() {}\n",
            "src/discount.rs": discount,
            "src/discount/rates.rs": HEAD_WITH_TESTS,
        },
    )
    assert result.text("src/lib.rs") == "pub fn run() {}\npub mod discount;\n"
    assert result.text("src/discount.rs") == HEAD_TESTS + "mod rates;\n"
    assert result.text("src/discount/rates.rs") == HEAD_TESTS


def test_vint_hp_07_wiring_is_appended_after_a_kept_test_module(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[VINT-HP-07] [Tier C - Integration] A declaration for a kept module is appended at the end of the file."""
    result = revert(
        tmp_path,
        monkeypatch,
        {"Cargo.toml": CARGO, "src/lib.rs": "pub mod cart;\n\n" + BASE_TESTS},
        {
            "src/lib.rs": "pub mod cart;\npub mod discount;\n\n" + HEAD_TESTS,
            "src/discount.rs": HEAD_WITH_TESTS,
        },
    )
    assert result.text("src/lib.rs") == (
        "pub mod cart;\n\n" + HEAD_TESTS + "pub mod discount;\n"
    )


@pytest.mark.parametrize(
    ("prefix", "appended"),
    [
        pytest.param("/*\nmod ghost;\n*/\n", "", id="block-comment"),
        pytest.param('const NOTE: &str = "\nmod ghost;\n";\n', "", id="string-literal"),
        pytest.param('const NOTE: &str = r#"\nmod ghost;\n"#;\n', "", id="raw-string"),
        pytest.param("mod outer {\n    mod ghost;\n}\n", "", id="inner-block"),
        pytest.param(
            "/*\nmod ghost;\n*/\npub mod ghost;\n",
            "pub mod ghost;\n",
            id="code-after-comment",
        ),
    ],
)
def test_vint_module_wiring_ignores_declarations_in_comments_literals_and_blocks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, prefix: str, appended: str
) -> None:
    """Only a top-level mod declaration in code is re-appended; text that reads like one is not."""
    base_text = "pub fn run() {}\n"
    result = revert(
        tmp_path,
        monkeypatch,
        {"Cargo.toml": CARGO, "src/lib.rs": base_text, "src/ghost.rs": BASE_FN},
        {"src/lib.rs": prefix + base_text},
    )
    assert result.text("src/lib.rs") == base_text + appended


def test_vint_hp_07_probe_failures_are_returned_per_stack_and_never_raised(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[VINT-HP-07] [Tier C - Integration] A failing or crashing probe is recorded under its stack id."""
    repo, merge_base = epic_repo(
        tmp_path, {"src/a.py": "A = 0\n"}, {"src/a.py": "A = 1\n"}
    )
    proof = proof_module()

    def crash(_: Path) -> NoReturn:
        raise RuntimeError("probe crashed")

    monkeypatch.setattr(
        proof,
        "STATE_PROBES",
        {
            "rust": lambda _: "error: bad manifest",
            "web": lambda _: None,
            "python": crash,
        },
    )
    plan = proof.compute_revert_set(repo, merge_base)
    outcome = proof.apply_revert(detached_worktree(tmp_path, repo), plan)
    assert outcome.probe_failures == {
        "rust": "error: bad manifest",
        "python": "RuntimeError: probe crashed",
    }


@pytest.mark.parametrize(
    ("manifest", "exit_code", "expected", "called"),
    [
        pytest.param(
            True, 101, "line 3\nline 4\nline 5\nline 6\nline 7", True, id="fails"
        ),
        pytest.param(True, 0, None, True, id="passes"),
        pytest.param(False, 101, None, False, id="no-manifest"),
    ],
)
def test_vint_hp_07_rust_probe_runs_cargo_metadata_when_the_worktree_has_a_manifest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    manifest: bool,
    exit_code: int,
    expected: str | None,
    called: bool,
) -> None:
    """[VINT-HP-07] [Tier C - Integration] The Rust probe returns the last five output lines of a failed cargo metadata."""
    log = stub_cargo(tmp_path, monkeypatch, exit_code, 7)
    worktree = tmp_path / "wt"
    worktree.mkdir()
    if manifest:
        (worktree / "Cargo.toml").write_text(CARGO, encoding="utf-8")
    assert proof_module().STATE_PROBES["rust"](worktree) == expected
    assert log.exists() is called
    if called:
        assert log.read_text(encoding="utf-8").strip() == (
            "metadata --no-deps --format-version 1"
        )


def test_vint_hp_07_rust_probe_is_skipped_without_cargo_on_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[VINT-HP-07] [Tier C - Integration] Without cargo on PATH the Rust probe has nothing to run and passes."""
    (tmp_path / "Cargo.toml").write_text(CARGO, encoding="utf-8")
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    assert proof_module().STATE_PROBES["rust"](tmp_path) is None


def test_vint_hp_07_rust_probe_that_times_out_returns_a_failure_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[VINT-HP-07] [Tier C - Integration] A cargo metadata that outlives 120 seconds is a probe failure."""
    stub_cargo(tmp_path, monkeypatch, 0, 1)
    worktree = tmp_path / "wt"
    worktree.mkdir()
    (worktree / "Cargo.toml").write_text(CARGO, encoding="utf-8")
    seen: dict[str, Any] = {}

    def too_slow(command: list[str], **kwargs: Any) -> NoReturn:
        seen.update(kwargs)
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", too_slow)
    failure = proof_module().STATE_PROBES["rust"](worktree)
    assert seen["timeout"] == 120
    assert failure is not None and "120" in failure


def test_vint_hp_07_the_probe_runs_inside_apply_revert_after_the_revert(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[VINT-HP-07] [Tier C - Integration] apply_revert runs the built-in Rust probe on the reverted worktree."""
    stub_cargo(tmp_path, monkeypatch, 101, 2)
    repo, merge_base = epic_repo(
        tmp_path,
        {"Cargo.toml": CARGO, "src/lib.rs": "pub fn a() {}\n"},
        {"src/lib.rs": "pub fn b() {}\n"},
    )
    proof = proof_module()
    plan = proof.compute_revert_set(repo, merge_base)
    outcome = proof.apply_revert(detached_worktree(tmp_path, repo), plan)
    assert outcome.probe_failures == {"rust": "line 1\nline 2"}


@pytest.mark.parametrize(
    ("command", "stack"),
    [
        pytest.param("cargo test -p demo", "rust", id="plain"),
        pytest.param(
            "/home/dev/.cargo/bin/cargo nextest run", "rust", id="absolute-program"
        ),
        pytest.param(
            "cd crates/core && RUST_LOG=debug cargo test", "rust", id="after-a-chain"
        ),
        pytest.param("cargo test --name 'unterminated", "rust", id="unbalanced-quote"),
        pytest.param("python3 -m pytest -q tests", None, id="other-runner"),
        pytest.param("cargo-nextest run", None, id="program-name-must-be-equal"),
    ],
)
def test_vint_hp_07_row_stack_names_the_stack_of_a_command(
    command: str, stack: str | None
) -> None:
    """[VINT-HP-07] [Tier C - Integration] row_stack matches the base name of any shell token against the probe programs."""
    proof = proof_module()
    assert proof.row_stack(command) == stack
    assert proof.STATE_PROBES.keys() == proof.PROBE_PROGRAMS.keys() == {"rust"}
