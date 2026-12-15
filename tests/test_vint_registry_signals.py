"""Registry signals of the verification proof.

Runner no-tests rules, the Rust inline-test splitter, proof keep globs, the test-path
classifier and the `proof_keep_globs` key of the provider contract.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import vint_support as support

registry = support.load_script_module("_stack_lifecycle_registry")
provider_common = support.load_script_module("_provider_manifest_common")

FIXTURES = support.KIT_ROOT / "tests" / "fixtures" / "vint_runner_output"
STACKS = ("android", "flutter", "ios", "python", "rust", "web")
KEEP_SCHEMA = {
    "type": "array",
    "minItems": 1,
    "items": {"type": "string", "minLength": 1},
}
BUILTIN_KEEP_GLOBS = {
    "rust": ("Cargo.toml", "Cargo.lock", "rust-toolchain*", "**/.cargo/config.toml"),
    "python": ("pyproject.toml", "uv.lock", "poetry.lock", "requirements*.txt"),
    "web": (
        "package.json",
        "pnpm-lock.yaml",
        "package-lock.json",
        "yarn.lock",
        "tsconfig*.json",
    ),
    "flutter": ("pubspec.yaml", "pubspec.lock", "analysis_options.yaml"),
    "android": ("*.gradle", "*.gradle.kts", "gradle.properties", "**/gradle/**"),
    "ios": (
        "Package.swift",
        "Package.resolved",
        "Podfile",
        "Podfile.lock",
        "**/*.xcodeproj/**",
    ),
}


def manifest_records() -> list[dict[str, Any]]:
    manifest = json.loads((FIXTURES / "MANIFEST.json").read_text(encoding="utf-8"))
    return list(manifest["fixtures"])


def captured_output(name: str) -> str:
    """The runner text of a fixture, after the header that ends with `# ---`."""
    text = (FIXTURES / name).read_text(encoding="utf-8")
    return text.split("# ---\n", 1)[1]


def repo_with_manifests(tmp_path: Path, manifests: dict[str, Any]) -> Path:
    return support.make_repo(
        tmp_path,
        {
            f".agents/quality/{stack}-quality.json": json.dumps(body)
            for stack, body in manifests.items()
        },
    )


RECORDS = manifest_records()


@pytest.mark.parametrize("record", RECORDS, ids=[r["file"] for r in RECORDS])
def test_vint_ec_05_no_tests_ran_recognises_captured_runner_output(
    record: dict[str, Any],
) -> None:
    """[VINT-EC-05] [Tier A - Unit] Every captured fixture yields the manifest's value."""
    got = registry.no_tests_ran(
        record["command"], record["exit"], captured_output(record["file"])
    )
    assert got is record["no_tests_ran"]


def test_vint_ec_05_manifest_names_the_scenario_fixtures() -> None:
    """[VINT-EC-05] [Tier A - Unit] The five no-match and two build-break fixtures exist."""
    flags = {r["file"]: r["no_tests_ran"] for r in RECORDS}
    no_match = (
        "cargo_test_no_match.txt",
        "cargo_nextest_no_match.txt",
        "pytest_node_missing.txt",
        "pytest_file_missing.txt",
        "pytest_deselected.txt",
    )
    build_break = ("pytest_collection_error.txt", "cargo_test_compile_error.txt")
    assert [flags[name] for name in no_match] == [True] * len(no_match)
    assert [flags[name] for name in build_break] == [False] * len(build_break)


@pytest.mark.parametrize(
    ("command", "exit_code", "output", "expected"),
    [
        ("pytest -q tests", 5, "", True),
        ("python3 -m pytest -q tests", 4, "no tests ran in 0.00s\n", True),
        ("uv run python -m pytest -k x", 5, "", True),
        ("python3 -m pytest -k 'unterminated", 5, "", True),
        ("python3 -m pytest -q tests", 4, "1 error in 0.01s\n", False),
        ("python3 -m pytest -q tests", 1, "1 failed, 2 passed in 0.02s\n", False),
        ("python3 -m pytest -q tests", 0, "3 passed in 0.02s\n", False),
        ("cargo test", 0, "running 0 tests\n\nrunning 0 tests\n", True),
        ("cargo test", 0, "running 0 tests\r\nrunning 0 tests\r\n", True),
        ("cargo test", 0, "running 0 tests\nrunning 2 tests\n", False),
        ("cargo test", 0, "running 1 test\n", False),
        ("cargo test", 0, "test result: ok. 0 passed\n", False),
        ("cargo test", 101, "running 0 tests\n", False),
        ("cd crate && cargo test --lib x", 0, "running 0 tests\n", True),
        ("cargo build", 0, "running 0 tests\n", False),
        ("cargo nextest run", 4, "error: no tests to run\n", True),
        ("cargo nextest run", 4, "error: could not compile\n", False),
        ("cargo nextest run", 0, "error: no tests to run\n", False),
        ("fvm flutter test --plain-name x", 79, "No tests ran.\n", True),
        ("flutter test", 79, "Test directory not found.\n", False),
        ("flutter test", 1, "No tests ran.\n", False),
        (
            "swift test --filter X",
            0,
            "warning: No matching test cases were run\n",
            True,
        ),
        ("swift test --filter X", 0, "Build complete!\n", False),
        (
            "swift test --filter X",
            1,
            "warning: No matching test cases were run\n",
            False,
        ),
        ("node --test --test-name-pattern x", 0, "ℹ tests 1\n", False),
        ("make test", 5, "no tests ran in 0.00s\n", False),
    ],
)
def test_vint_ec_05_no_tests_ran_rules_by_runner(
    command: str, exit_code: int, output: str, expected: bool
) -> None:
    """[VINT-EC-05] [Tier A - Unit] Each runner rule and its negative branch."""
    assert registry.no_tests_ran(command, exit_code, output) is expected


def test_vint_ec_05_no_tests_ran_is_false_without_an_exit_code() -> None:
    """[VINT-EC-05] [Tier A - Unit] An unknown exit code never reports no tests."""
    assert registry.no_tests_ran("python3 -m pytest -q", None, "no tests ran") is False


LIB = "pub fn add(a: i32, b: i32) -> i32 {\n    a + b\n}\n"
LIB_2 = "pub fn sub(a: i32, b: i32) -> i32 {\n    a - b\n}\n"
MOD_TESTS = (
    "#[cfg(test)]\nmod tests {\n    use super::*;\n\n"
    "    #[test]\n    fn adds() {\n        assert_eq!(add(1, 2), 3);\n    }\n}\n"
)


def test_vint_hp_06_splitter_separates_trailing_test_module() -> None:
    """[VINT-HP-06] [Tier A - Unit] A trailing test module splits; a stray test does not."""
    source = f"{LIB}\n{LIB_2}\n{MOD_TESTS}"
    split = registry.split_rust_inline_tests(source)
    assert split.kind == "trailing"
    assert split.production == f"{LIB}\n{LIB_2}\n"
    assert len(split.production) == source.index("#[cfg(test)]")
    assert split.tests.startswith("#[cfg(test)]")
    assert split.tests.rstrip().endswith("}")
    assert split.production + split.tests == source

    stray = f"{LIB}\n#[test]\nfn stray() {{}}\n\n{LIB_2}\n{MOD_TESTS}"
    assert registry.split_rust_inline_tests(stray).kind == "unsplittable"


TRAILING_SOURCES = {
    "comments_and_attributes_between": (
        f"{LIB}\n#[cfg(test)]\n// the tests\n#[allow(clippy::unwrap_used)]\n"
        "/* more */\nmod tests {\n    #[test]\n    fn t() {}\n}\n"
    ),
    "braces_inside_literals": (
        LIB
        + "\n#[cfg(test)]\nmod tests {\n"
        + "    const A: &str = \"}{\";\n    const B: char = '}';\n"
        + "    const C: u8 = b'{';\n"
        + '    const D: &str = r#"} "quoted" {"#;\n'
        + '    const E: &str = "escaped \\" } quote";\n'
        + "    // } in a line comment {\n    /* } /* nested { */ } */\n"
        + "    #[test]\n    fn t() {}\n}\n"
    ),
    "lifetimes_and_escaped_char_in_production": (
        "pub fn pick<'a>(a: &'a str, _b: &'a str) -> &'a str {\n    a\n}\n"
        "const QUOTE: char = '\\'';\n"
        "\n#[cfg(test)]\nmod tests {\n    #[test]\n    fn t() {}\n}\n"
    ),
    "trailing_comment_and_blank_lines": (
        f"{LIB}\n{MOD_TESTS.rstrip()}\n\n// end of file\n/* done */\n\n"
    ),
    "tokio_test_inside_module": (
        f"{LIB}\n#[cfg(test)]\nmod tests {{\n"
        '    #[tokio::test(flavor = "multi_thread")]\n    async fn t() {}\n}\n'
    ),
    "no_trailing_newline": f"{LIB}{MOD_TESTS.rstrip()}",
}

UNSPLITTABLE_SOURCES = {
    "test_function_without_module": f"{LIB}\n#[test]\nfn lone() {{}}\n",
    "tokio_test_without_module": f"{LIB}\n#[tokio::test]\nasync fn lone() {{}}\n",
    "test_function_before_the_module": f"{LIB}\n#[test]\nfn a() {{}}\n\n{MOD_TESTS}",
    "cfg_test_on_a_function": f"{LIB}\n#[cfg(test)]\nfn helper() {{}}\n",
    "cfg_test_declares_a_file_module": f"{LIB}\n#[cfg(test)]\nmod tests;\n",
    "two_test_modules": f"{LIB}\n{MOD_TESTS}\n{MOD_TESTS.replace('tests', 'more')}",
    "code_after_the_test_module": f"{LIB}\n{MOD_TESTS}\n{LIB_2}",
    "cfg_test_nested_in_an_impl": (
        "impl Foo {\n    #[cfg(test)]\n    fn probe() {}\n}\n"
    ),
    "cfg_test_nested_before_the_module": (
        f"impl Foo {{\n    #[cfg(test)]\n    fn probe() {{}}\n}}\n\n{MOD_TESTS}"
    ),
    "unbalanced_braces": f"{LIB}\n#[cfg(test)]\nmod tests {{\n    #[test]\n    fn t() {{}}\n",
    "extra_closing_brace": f"{LIB}}}\n\n{MOD_TESTS}",
    "unterminated_block_comment": "#[test]\nfn t() {}\n/* never closed\n",
    "unterminated_string": '#[test]\nfn t() {}\nconst S: &str = "never closed;\n',
}

NONE_SOURCES = {
    "plain_production": f"{LIB}\n{LIB_2}",
    "empty": "",
    "attribute_text_only_in_comments_and_strings": (
        '// #[cfg(test)]\n/// ```\n/// #[test]\n/// ```\nconst S: &str = "#[test]";\n'
        'const R: &str = r#"#[cfg(test)]"#;\n'
    ),
    "cfg_with_another_predicate": '#[cfg(feature = "test")]\nfn gated() {}\n',
    "unterminated_string_without_attributes": 'const S: &str = "never closed;\n',
    "unbalanced_braces_without_attributes": "fn broken() {\n",
}


@pytest.mark.parametrize(
    "source", list(TRAILING_SOURCES.values()), ids=list(TRAILING_SOURCES)
)
def test_vint_hp_06_trailing_layouts_split_at_the_cfg_test_attribute(
    source: str,
) -> None:
    """[VINT-HP-06] [Tier A - Unit] Trailing layouts split without losing a character."""
    split = registry.split_rust_inline_tests(source)
    assert split.kind == "trailing"
    assert split.production + split.tests == source
    assert split.tests.startswith("#[cfg(test)]")
    assert "#[cfg(test)]" not in split.production


@pytest.mark.parametrize(
    "source", list(UNSPLITTABLE_SOURCES.values()), ids=list(UNSPLITTABLE_SOURCES)
)
def test_vint_hp_06_unsplittable_layouts_return_empty_parts(source: str) -> None:
    """[VINT-HP-06] [Tier A - Unit] A layout the splitter cannot prove returns nothing."""
    split = registry.split_rust_inline_tests(source)
    assert (split.kind, split.production, split.tests) == ("unsplittable", "", "")


@pytest.mark.parametrize("source", list(NONE_SOURCES.values()), ids=list(NONE_SOURCES))
def test_vint_hp_06_sources_without_a_test_attribute_stay_whole(source: str) -> None:
    """[VINT-HP-06] [Tier A - Unit] No test attribute means the source is all production."""
    split = registry.split_rust_inline_tests(source)
    assert (split.kind, split.production, split.tests) == ("none", source, "")


@pytest.mark.parametrize("stack", STACKS)
def test_vint_ec_17_schema_declares_proof_keep_globs(stack: str) -> None:
    """[VINT-EC-17] [Tier A - Unit] Every provider schema declares the optional key."""
    path = (
        support.KIT_ROOT
        / "skills"
        / f"{stack}-quality-check"
        / "resources"
        / "schemas"
        / f"{stack}-quality.schema.json"
    )
    schema = json.loads(path.read_text(encoding="utf-8"))
    assert schema["properties"]["proof_keep_globs"] == KEEP_SCHEMA
    assert "proof_keep_globs" not in schema.get("required", [])
    assert schema["additionalProperties"] is False


@pytest.mark.parametrize(
    "value",
    [["Cargo.toml", "deny.toml"], ["Cargo.toml"], ["*.lock", "gradle/**"]],
)
def test_vint_ec_17_validator_accepts_a_list_of_globs(value: list[str]) -> None:
    """[VINT-EC-17] [Tier A - Unit] A non-empty list of non-empty strings is valid."""
    assert (
        provider_common.validate_additive_provider_fields({"proof_keep_globs": value})
        == []
    )


@pytest.mark.parametrize(
    "value",
    ["Cargo.toml", [], [""], ["Cargo.toml", 7], [["Cargo.toml"]], {"a": "b"}, None, 3],
)
def test_vint_ec_17_validator_rejects_a_malformed_value(value: Any) -> None:
    """[VINT-EC-17] [Tier A - Unit] Anything but a non-empty list of strings is rejected."""
    findings = provider_common.validate_additive_provider_fields(
        {"proof_keep_globs": value}
    )
    assert [f["code"] for f in findings] == ["invalid_proof_keep_globs"]
    assert findings[0]["field"] == "proof_keep_globs"


def test_vint_ec_17_validator_ignores_manifests_without_the_key() -> None:
    """[VINT-EC-17] [Tier A - Unit] The key is optional."""
    assert provider_common.validate_additive_provider_fields({}) == []


@pytest.mark.parametrize(("stack", "expected"), list(BUILTIN_KEEP_GLOBS.items()))
def test_vint_ec_17_builtin_stacks_declare_their_keep_globs(
    stack: str, expected: tuple[str, ...]
) -> None:
    """[VINT-EC-17] [Tier A - Unit] The built-in keep list of each stack."""
    assert registry.BUILTIN_STACKS[stack].proof_keep_globs == expected


def test_vint_ec_17_keep_globs_are_the_sorted_builtin_union(tmp_path: Path) -> None:
    """[VINT-EC-17] [Tier A - Unit] Without manifests the result is the union of stacks."""
    repo = support.make_repo(tmp_path, {})
    union = sorted({g for globs in BUILTIN_KEEP_GLOBS.values() for g in globs})
    assert registry.proof_keep_globs(repo) == tuple(union)


def test_vint_ec_17_manifest_override_replaces_the_stack_list(tmp_path: Path) -> None:
    """[VINT-EC-17] [Tier A - Unit] A rust manifest list replaces only the rust globs."""
    repo = repo_with_manifests(
        tmp_path, {"rust": {"proof_keep_globs": ["Cargo.toml", "deny.toml"]}}
    )
    manifest = json.loads(
        (repo / ".agents" / "quality" / "rust-quality.json").read_text("utf-8")
    )
    assert provider_common.validate_additive_provider_fields(manifest) == []
    got = registry.proof_keep_globs(repo)
    assert "deny.toml" in got
    assert "pyproject.toml" in got
    assert "Cargo.lock" not in got
    assert list(got) == sorted(got)


def test_vint_ec_17_malformed_override_keeps_the_builtin_list(tmp_path: Path) -> None:
    """[VINT-EC-17] [Tier A - Unit] The registry ignores a value the validator rejects."""
    repo = repo_with_manifests(tmp_path, {"rust": {"proof_keep_globs": "Cargo.toml"}})
    got = registry.proof_keep_globs(repo)
    assert "Cargo.lock" in got
    assert "deny.toml" not in got


def test_vint_ec_17_custom_stack_can_declare_keep_globs(tmp_path: Path) -> None:
    """[VINT-EC-17] [Tier A - Unit] A custom stack contributes its own globs."""
    repo = repo_with_manifests(
        tmp_path,
        {"zig": {"extensions": [".zig"], "proof_keep_globs": ["build.zig.zon"]}},
    )
    assert "build.zig.zon" in registry.proof_keep_globs(repo)


@pytest.mark.parametrize(
    ("rel_path", "globs", "expected"),
    [
        ("Cargo.toml", ["Cargo.toml"], True),
        ("crates/core/Cargo.toml", ["Cargo.toml"], True),
        ("./Cargo.toml", ["Cargo.toml"], True),
        ("crates\\core\\Cargo.toml", ["Cargo.toml"], True),
        ("Cargo.toml.bak", ["Cargo.toml"], False),
        ("rust-toolchain.toml", ["rust-toolchain*"], True),
        ("app/build.gradle.kts", ["*.gradle.kts"], True),
        (".cargo/config.toml", [".cargo/config.toml"], True),
        ("crate/.cargo/config.toml", [".cargo/config.toml"], False),
        ("gradle/wrapper/gradle-wrapper.properties", ["gradle/**"], True),
        ("App.xcodeproj/project.pbxproj", ["*.xcodeproj/**"], True),
        ("src/lib.rs", ["Cargo.toml", "Cargo.lock"], False),
        ("Cargo.toml", [], False),
    ],
)
def test_vint_ec_17_is_proof_kept_path_matches_name_or_whole_path(
    rel_path: str, globs: list[str], expected: bool
) -> None:
    """[VINT-EC-17] [Tier A - Unit] A glob without `/` matches the file name at any depth."""
    assert registry.is_proof_kept_path(rel_path, globs) is expected


def test_vint_ec_17_is_test_path_uses_builtin_and_configured_globs(
    tmp_path: Path,
) -> None:
    """[VINT-EC-17] [Tier A - Unit] The one definition of a test path in the epic."""
    repo = repo_with_manifests(
        tmp_path,
        {
            "rust": {
                "test_routing": {
                    "canonical_test_globs": ["qa/**/*.rs"],
                    "forbidden_test_globs": ["forbidden/**"],
                    "paired_source_globs": ["paired/**"],
                    "lcov_unit_test_globs": ["checks/*.rs"],
                }
            },
            "python": {"test_routing": {"canonical_test_globs": ["acceptance/**"]}},
        },
    )
    globs = registry.test_path_globs(repo)
    assert globs == ("acceptance/**", "checks/*.rs", "qa/**/*.rs")

    assert registry.is_test_path("tests/api.rs") is True
    assert registry.is_test_path("src/geometry_test.rs") is True
    assert registry.is_test_path("qa/deep/case.rs") is False
    assert registry.is_test_path("qa/deep/case.rs", globs) is False
    assert registry.is_test_path("checks/case.rs", globs) is False
    assert registry.is_test_path("acceptance/case.py", globs) is True
    assert registry.is_test_path("forbidden/case.rs", globs) is False
    assert registry.is_test_path("src/lib.rs", globs) is False


def test_vint_ec_17_test_path_globs_are_empty_without_manifests(tmp_path: Path) -> None:
    """[VINT-EC-17] [Tier A - Unit] No provider manifest means no configured test globs."""
    assert registry.test_path_globs(support.make_repo(tmp_path, {})) == ()
