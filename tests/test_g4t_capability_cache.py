"""Tests for the content-addressed capability cache shared across worktrees.

Covers BDD Scenarios:
- G4T-HP-09: A capability with an unchanged closure is served from the cache
- G4T-HP-10: Worktrees of one repository share the cache
- G4T-EC-08: A committed change inside the closure is a cache miss
- G4T-EC-09: A change to the command or to a key command output is a cache miss
- G4T-EC-10: Capabilities without a cache entry always run live and malformed entries are rejected
- G4T-ST-05: Profile release never reads the cache and refreshes the record
- G4T-AR-03: A dirty closure bypasses the cache in both directions
- G4T-AR-04: Only a passing live run is stored
- G4T-AR-05: The cache engine never reads or writes outside the repository and its git common directory
- G4T-FR-04: A corrupt cache record falls back to a live run
- G4T-FR-05: A record whose stored artifact is missing is ignored
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
import importlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILLS_DIR = REPO_ROOT / "skills"
QC_SCRIPTS = SKILLS_DIR / "quality_check" / "resources" / "scripts"
VERIFY_SCRIPT = QC_SCRIPTS / "verify_polyglot_registry.py"

PROVIDER_ID = "python-core"
PYTHON_SKILL = "d3nexus:python-quality-check"
WEB_SKILL = "d3nexus:web-quality-check"
ALL_PROFILES = ["pr", "epic", "scheduled", "release"]
ALL_STACKS = ("python", "rust", "flutter", "android", "ios", "web")
SCRIPT_DIRS = [
    QC_SCRIPTS,
    *(SKILLS_DIR / f"{s}-quality-check" / "resources" / "scripts" for s in ALL_STACKS),
]
CACHE_ENTRY: dict[str, Any] = {"closure": ["src"], "artifacts": ["build/cov.xml"]}
RECORD_NAME = f"{PROVIDER_ID}__coverage.json"


def _load_qc_module(name: str) -> Any:
    """Import a kit script by module name with every quality script dir on sys.path."""
    for directory in SCRIPT_DIRS:
        if str(directory) not in sys.path:
            sys.path.insert(0, str(directory))
    return importlib.import_module(name)


def _engine() -> Any:
    return _load_qc_module("_capability_cache")


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test Engineer",
            "-c",
            "user.email=test@example.com",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _commit_all(repo: Path, message: str) -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)


def _head(repo: Path) -> str:
    return _git(repo, "rev-parse", "HEAD")


def _command(
    name: str,
    *,
    exit_code: int = 0,
    artifact: str | None = None,
    extra: Sequence[str] = (),
    after: Sequence[str] = (),
) -> list[str]:
    """Return a command that appends a line to build/markers/<name>, optionally writes an artifact, runs the after lines, then exits."""
    lines = [
        "import pathlib, sys",
        "marks = pathlib.Path('build/markers')",
        "marks.mkdir(parents=True, exist_ok=True)",
        f"with (marks / '{name}').open('a') as fh:",
        "    fh.write('ran\\n')",
        f"runs = len((marks / '{name}').read_text().splitlines())",
    ]
    if artifact is not None:
        lines.append(f"pathlib.Path('{artifact}').write_text(f'run-{{runs}}')")
    lines.extend(after)
    lines.append(f"sys.exit({exit_code})")
    return [sys.executable, "-c", "\n".join(lines) + "\n", *extra]


def _python_manifest(
    *,
    cache: Mapping[str, Any] | None = CACHE_ENTRY,
    coverage_exit: int = 0,
    coverage_extra: Sequence[str] = (),
    epic: Sequence[str] = ("architecture", "coverage"),
) -> dict[str, Any]:
    manifest: dict[str, Any] = {
        "schema_version": 1,
        "capabilities": {
            "architecture": _command("architecture"),
            "test": _command("test"),
            "coverage": {
                "command": _command(
                    "coverage",
                    exit_code=coverage_exit,
                    artifact="build/cov.xml",
                    extra=coverage_extra,
                ),
                "threshold": 0.0,
            },
        },
        "profiles": {
            "pr": ["coverage"],
            "epic": list(epic),
            "release": ["coverage"],
        },
    }
    if cache is not None:
        manifest["capability_cache"] = {"coverage": dict(cache)}
    return manifest


def _write_quality_files(
    repo: Path, *, provider_id: str, skill: str, manifest_name: str, manifest: Any
) -> None:
    quality = repo / ".agents" / "quality"
    quality.mkdir(parents=True, exist_ok=True)
    registry = {
        "schema_version": 1,
        "providers": [
            {
                "id": provider_id,
                "skill": skill,
                "required": True,
                "profiles": ALL_PROFILES,
            }
        ],
    }
    (quality / "check_quality.json").write_text(json.dumps(registry), encoding="utf-8")
    (quality / manifest_name).write_text(json.dumps(manifest), encoding="utf-8")


def _plain_repo(root: Path) -> Path:
    """Create a committed repository with a tracked src/ and git-ignored build/ and toolchain.txt."""
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main")
    (root / "src").mkdir()
    (root / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    (root / ".gitignore").write_text("build/\ntoolchain.txt\n", encoding="utf-8")
    _commit_all(root, "Initial fixture")
    return root


def _cache_repo(root: Path, manifest: Mapping[str, Any] | None = None) -> Path:
    """Create a python-provider fixture repository whose coverage capability has a cache entry."""
    repo = _plain_repo(root)
    _write_quality_files(
        repo,
        provider_id=PROVIDER_ID,
        skill=PYTHON_SKILL,
        manifest_name="python-quality.json",
        manifest=manifest if manifest is not None else _python_manifest(),
    )
    _commit_all(repo, "Add quality manifest")
    return repo


def _web_cache_repo(
    root: Path,
    coverage_command: Sequence[str] | None = None,
    cache_entry: Mapping[str, Any] = CACHE_ENTRY,
) -> Path:
    repo = _plain_repo(root)
    names = ["type_check", "lint", "test_unit"]
    capabilities: dict[str, Any] = {name: _command(name) for name in names}
    capabilities["coverage"] = {
        "command": list(
            coverage_command or _command("coverage", artifact="build/cov.xml")
        ),
        "threshold": 0.0,
    }
    _write_quality_files(
        repo,
        provider_id="web-quality",
        skill=WEB_SKILL,
        manifest_name="web-quality.json",
        manifest={
            "schema_version": 1,
            "capabilities": capabilities,
            "profiles": {"pr": [*names, "coverage"], "scheduled": ["coverage"]},
            "capability_cache": {"coverage": dict(cache_entry)},
        },
    )
    _commit_all(repo, "Add web quality manifest")
    return repo


PROFILE_BY_FLAVOR = {"python": "epic", "web": "pr"}
PROVIDER_BY_FLAVOR = {"python": PROVIDER_ID, "web": "web-quality"}


def _hooked_coverage_repo(
    root: Path,
    flavor: str,
    hook: Sequence[str],
    cache_entry: Mapping[str, Any] = CACHE_ENTRY,
) -> Path:
    """Create a python or web cache fixture whose coverage command also runs the hook lines."""
    command = _command("coverage", artifact="build/cov.xml", after=hook)
    if flavor == "web":
        return _web_cache_repo(root, command, cache_entry)
    manifest = _python_manifest(cache=cache_entry)
    manifest["capabilities"]["coverage"]["command"] = command
    return _cache_repo(root, manifest)


def _run(
    repo: Path, profile: str
) -> tuple[subprocess.CompletedProcess[str], dict[str, Any]]:
    """Run the quality runner in repo and return the process with its parsed JSON result."""
    env = {**os.environ, "D3NEXUS_LOCK_DIR": str(repo.parent / "locks")}
    proc = subprocess.run(
        [
            sys.executable,
            str(VERIFY_SCRIPT),
            str(repo / ".agents" / "quality" / "check_quality.json"),
            "--profile",
            profile,
            "--execute",
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.stdout.strip(), proc.stderr
    return proc, json.loads(proc.stdout)


def _provider(result: Mapping[str, Any], provider_id: str = PROVIDER_ID) -> Any:
    providers: list[dict[str, Any]] = result["aggregated"]["providers"]
    return next(p for p in providers if p["provider_id"] == provider_id)


def _coverage_check(result: Mapping[str, Any], provider_id: str = PROVIDER_ID) -> Any:
    checks = {c["id"]: c for c in _provider(result, provider_id)["checks"]}
    return checks["coverage"]


def _marker_lines(repo: Path, name: str) -> int:
    marker = repo / "build" / "markers" / name
    return len(marker.read_text().splitlines()) if marker.is_file() else 0


def _cache_dir(repo: Path) -> Path:
    common = Path(_git(repo, "rev-parse", "--git-common-dir"))
    return (repo / common).resolve() / "d3nexus" / "quality-cache"


def _record_path(repo: Path) -> Path:
    return _cache_dir(repo) / RECORD_NAME


def _record(repo: Path) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(_record_path(repo).read_text(encoding="utf-8"))
    return loaded


def _stored_copy(repo: Path, name: str, artifact: str) -> Path:
    """Return the stored copy of an artifact in the generation the record of name publishes."""
    record = json.loads((_cache_dir(repo) / f"{name}.json").read_text(encoding="utf-8"))
    return _cache_dir(repo) / "artifacts" / name / record["generation"] / artifact


def _stored_artifact(repo: Path) -> Path:
    return _stored_copy(repo, f"{PROVIDER_ID}__coverage", "build/cov.xml")


def _cached_after_first_run(
    root: Path, manifest: Mapping[str, Any] | None = None
) -> Path:
    """Return a cache fixture repository after one passing epic run stored its record."""
    repo = _cache_repo(root, manifest)
    proc, _ = _run(repo, "epic")
    assert proc.returncode == 0, proc.stdout
    assert _record_path(repo).is_file()
    return repo


def _is_hit(check: Mapping[str, Any]) -> bool:
    return str(check["summary"]).startswith("cache_hit")


def _lookup(
    repo: Path,
    entry: Mapping[str, Any] = CACHE_ENTRY,
    *,
    profile: str = "epic",
    command: Sequence[str] = ("tool",),
) -> dict[str, Any]:
    result: dict[str, Any] = _engine().lookup(
        repo,
        "prov",
        "coverage",
        entry,
        list(command),
        "main",
        profile,
        uses_base_ref=False,
    )
    return result


def _store(
    repo: Path,
    entry: Mapping[str, Any] = CACHE_ENTRY,
    *,
    command: Sequence[str] = ("tool",),
    duration: float = 1.0,
    expected_key: str | None = None,
) -> dict[str, Any]:
    extra = {} if expected_key is None else {"expected_key": expected_key}
    result: dict[str, Any] = _engine().store(
        repo,
        "prov",
        "coverage",
        entry,
        list(command),
        "main",
        duration,
        uses_base_ref=False,
        **extra,
    )
    return result


def _artifact_repo(root: Path) -> Path:
    """Create a plain repository holding the artifact build/cov.xml with the content 'original'."""
    repo = _plain_repo(root)
    (repo / "build").mkdir()
    (repo / "build" / "cov.xml").write_text("original")
    return repo


def _engine_record(repo: Path) -> Path:
    return _cache_dir(repo) / "prov__coverage.json"


def _engine_artifact(repo: Path) -> Path:
    return _stored_copy(repo, "prov__coverage", "build/cov.xml")


MALFORMED_CAPABILITY_CACHES: list[Any] = [
    {"coverage": {"closure": "src"}},
    {"coverage": {"closure": ["/abs"]}},
    {"coverage": {"closure": ["../x"]}},
    {"coverage": {"closure": ["src"], "artifacts": ["../out"]}},
    {"ghost": {"closure": ["src"]}},
    ["coverage"],
    {"coverage": "src"},
    {"coverage": {}},
    {"coverage": {"closure": []}},
    {"coverage": {"closure": ["src"], "artifacts": "build/cov.xml"}},
    {"coverage": {"closure": ["src"], "artifacts": [""]}},
    {"coverage": {"closure": ["src"], "key_commands": "git"}},
    {"coverage": {"closure": ["src"], "key_commands": [[]]}},
    {"coverage": {"closure": ["src"], "key_commands": [["git", 1]]}},
    {"coverage": {"closure": ["src"], "key_commands": ["git"]}},
    {"coverage": {"closure": ["src"], "unknown_key": 1}},
]


def _stack_validator(stack: str) -> Any:
    """Return the validate(config, profile) function of one stack provider."""
    module = _load_qc_module(f"validate_{stack}_quality")
    name = "validate_manifest" if stack == "web" else f"validate_{stack}_config"
    return getattr(module, name)


def _minimal_stack_manifest(stack: str) -> dict[str, Any]:
    if stack == "web":
        return {
            "schema_version": 1,
            "capabilities": {
                "type_check": ["npm", "run", "typecheck"],
                "lint": ["npm", "run", "lint"],
                "test_unit": ["npm", "run", "test:unit"],
                "test_e2e": ["npm", "run", "test:e2e"],
                "coverage": {"command": ["npm", "run", "coverage"], "threshold": 0.8},
            },
            "profiles": {
                "pr": ["type_check", "lint", "test_unit"],
                "epic": ["type_check", "lint", "test_unit", "test_e2e"],
            },
        }
    return {
        "schema_version": 1,
        "capabilities": {
            "lint": ["echo", "lint"],
            "architecture": ["echo", "arch"],
            "boundaries": ["echo", "boundaries"],
            "test": ["echo", "test"],
            "coverage": {"command": ["echo", "cov"], "threshold": 0.8},
        },
        "profiles": {
            "pr": ["lint", "test"],
            "epic": ["lint", "architecture", "boundaries", "test", "coverage"],
        },
    }


def test_g4t_hp_09_unchanged_closure_is_served_from_cache(tmp_path: Path) -> None:
    """[G4T-HP-09] A capability with an unchanged closure is served from the cache."""
    repo = _cache_repo(tmp_path / "repo")
    _run(repo, "epic")
    assert (repo / "build" / "cov.xml").read_text() == "run-1"
    (repo / "build" / "cov.xml").unlink()

    proc, result = _run(repo, "epic")

    check = _coverage_check(result)
    assert proc.returncode == 0
    assert _marker_lines(repo, "coverage") == 1
    assert check["status"] == "PASS"
    assert check["summary"].startswith("cache_hit")
    assert _head(repo) in check["summary"]
    assert (repo / "build" / "cov.xml").read_text() == "run-1"


class TestCapabilityCache_Integration:
    """Tier C1 scenarios of the capability cache; the class name is the runner provenance."""

    test_g4t_hp_09_unchanged_closure_is_served_from_cache = staticmethod(
        test_g4t_hp_09_unchanged_closure_is_served_from_cache
    )

    def test_g4t_hp_09_web_provider_serves_the_same_hit(self, tmp_path: Path) -> None:
        """[G4T-HP-09] The web capability loop serves a hit and writes a log the evidence reference resolves."""
        repo = _web_cache_repo(tmp_path / "repo")
        _run(repo, "pr")
        (repo / "build" / "cov.xml").unlink()

        proc, result = _run(repo, "pr")

        provider = _provider(result, "web-quality")
        check = _coverage_check(result, "web-quality")
        assert proc.returncode == 0
        assert _marker_lines(repo, "coverage") == 1
        assert check["status"] == "PASS"
        assert check["summary"] == f"cache_hit: reused PASS from {_head(repo)}"
        assert (repo / "build" / "cov.xml").read_text() == "run-1"
        evidence = {e["id"]: e for e in provider["evidence"]}
        log = (repo / evidence["coverage-evidence"]["location"]).read_text()
        assert log.startswith("$ ")
        assert log.splitlines()[-1] == f"CACHE HIT: reused PASS from {_head(repo)}"

    def test_g4t_hp_09_aborted_web_run_never_serves_a_hit(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[G4T-HP-09] A web run that is already aborted reports the capability as aborted, never as a cache hit."""
        repo = _web_cache_repo(tmp_path / "repo")
        _run(repo, "pr")
        monkeypatch.setenv("D3NEXUS_LOCK_DIR", str(tmp_path / "locks"))
        web = _load_qc_module("validate_web_quality")
        config = json.loads(
            (repo / ".agents" / "quality" / "web-quality.json").read_text()
        )
        hooks = {
            "is_aborted": lambda: True,
            "register_proc": lambda proc: False,
            "unregister_proc": lambda proc: None,
            "terminate_group": lambda proc: proc.kill(),
        }

        result = web.run_capabilities(
            config, "pr", _head(repo), repo, proc_hooks=hooks, host_slot_count=0
        )

        checks = {c["id"]: c for c in result["checks"]}
        assert checks["coverage"]["status"] == "FAIL"
        assert "aborted by signal" in checks["coverage"]["summary"]
        assert not _is_hit(checks["coverage"])

    def test_g4t_hp_09_engine_round_trip_restores_artifacts_and_reports_head(
        self, tmp_path: Path
    ) -> None:
        """[G4T-HP-09] A stored passing run is served back with its head, duration and restored artifacts."""
        repo = _artifact_repo(tmp_path / "repo")

        stored = _store(repo, duration=1.5)
        shutil.rmtree(repo / "build")
        hit = _lookup(repo, profile="pr")

        assert stored == {"stored": True, "reason": "stored"}
        assert hit == {
            "hit": True,
            "reason": "hit",
            "head_sha": _head(repo),
            "duration": 1.5,
        }
        assert (repo / "build" / "cov.xml").read_text() == "original"
        record = json.loads(_engine_record(repo).read_text())
        assert record["schema_version"] == _engine().CACHE_SCHEMA_VERSION
        assert record["command"] == ["tool"]
        assert record["artifacts"] == ["build/cov.xml"]
        assert datetime.fromisoformat(record["recorded_at"]).utcoffset() is not None

    def test_g4t_hp_10_worktrees_share_the_cache(self, tmp_path: Path) -> None:
        """[G4T-HP-10] Worktrees of one repository share the cache."""
        repo = _cached_after_first_run(tmp_path / "repo")
        linked = tmp_path / "linked"
        _git(repo, "worktree", "add", "-q", "--detach", str(linked), "HEAD")

        proc, result = _run(linked, "epic")

        assert proc.returncode == 0
        assert not (linked / "build" / "markers" / "coverage").exists()
        assert _is_hit(_coverage_check(result))
        assert (linked / "build" / "cov.xml").read_text() == "run-1"
        assert _cache_dir(linked) == _cache_dir(repo)
        assert [p.name for p in _cache_dir(repo).glob("*.json")] == [RECORD_NAME]

    def test_g4t_ec_08_committed_change_in_closure_is_a_miss(
        self, tmp_path: Path
    ) -> None:
        """[G4T-EC-08] A committed change inside the closure is a cache miss."""
        repo = _cached_after_first_run(tmp_path / "repo")
        (repo / "src" / "app.py").write_text("VALUE = 2\n")
        _commit_all(repo, "Change closure")

        _, result = _run(repo, "epic")

        assert _marker_lines(repo, "coverage") == 2
        assert not _is_hit(_coverage_check(result))
        assert _record(repo)["head_sha"] == _head(repo)

    def test_g4t_ec_09_command_change_is_a_miss(self, tmp_path: Path) -> None:
        """[G4T-EC-09] A command change committed outside the closure is a cache miss."""
        repo = _cached_after_first_run(tmp_path / "repo")
        _write_quality_files(
            repo,
            provider_id=PROVIDER_ID,
            skill=PYTHON_SKILL,
            manifest_name="python-quality.json",
            manifest=_python_manifest(coverage_extra=["--extra"]),
        )
        _commit_all(repo, "Add a command argument")

        _, result = _run(repo, "epic")

        assert _marker_lines(repo, "coverage") == 2
        assert not _is_hit(_coverage_check(result))

    def test_g4t_ec_09_key_command_output_change_is_a_miss(
        self, tmp_path: Path
    ) -> None:
        """[G4T-EC-09] A change to a key command output is a cache miss."""
        toolchain = [sys.executable, "-c", "print(open('toolchain.txt').read())"]
        manifest = _python_manifest(cache={**CACHE_ENTRY, "key_commands": [toolchain]})
        repo = _cache_repo(tmp_path / "repo", manifest)
        (repo / "toolchain.txt").write_text("1")
        _run(repo, "epic")
        _run(repo, "epic")
        assert _marker_lines(repo, "coverage") == 1
        (repo / "toolchain.txt").write_text("2")

        _, result = _run(repo, "epic")

        assert _marker_lines(repo, "coverage") == 2
        assert not _is_hit(_coverage_check(result))

    def test_g4t_ec_09_engine_key_depends_on_every_declared_input(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[G4T-EC-09] The key follows the closure, command, base ref and key command output, and fails closed."""
        engine = _engine()
        repo = _plain_repo(tmp_path / "repo")

        def key(
            command: Sequence[str] = ("tool",),
            *,
            entry: Mapping[str, Any] = CACHE_ENTRY,
            base_ref: str = "main",
            uses_base_ref: bool = False,
        ) -> str | None:
            return engine.compute_key(
                repo, entry, list(command), base_ref, uses_base_ref=uses_base_ref
            )

        base = key()
        assert base is not None and re.fullmatch(r"[0-9a-f]{64}", base)
        assert key(("tool", "--extra")) != base
        assert key(entry={"closure": ["missing_dir"]}) is None

        _git(repo, "branch", "other")
        (repo / "src" / "app.py").write_text("VALUE = 2\n")
        _commit_all(repo, "Move main")
        assert key() != base
        assert key(base_ref="main", uses_base_ref=True) != key(
            base_ref="other", uses_base_ref=True
        )
        assert key(base_ref="other") == key(base_ref="main")
        assert key(base_ref="no-such-ref", uses_base_ref=True) is None

        (repo / "toolchain.txt").write_text("1")
        probe = [sys.executable, "-c", "print(open('toolchain.txt').read())"]
        probed = {**CACHE_ENTRY, "key_commands": [probe]}
        first = key(entry=probed)
        (repo / "toolchain.txt").write_text("2")
        assert key(entry=probed) != first

        def with_key_command(argv: list[str]) -> str | None:
            return key(entry={**CACHE_ENTRY, "key_commands": [argv]})

        assert with_key_command([sys.executable, "-c", "raise SystemExit(3)"]) is None
        assert with_key_command(["no-such-binary-g4t"]) is None
        monkeypatch.setattr(engine, "KEY_COMMAND_TIMEOUT_SEC", 0.2)
        assert (
            with_key_command([sys.executable, "-c", "import time; time.sleep(5)"])
            is None
        )
        assert key(entry={"artifacts": []}) is None
        assert key(entry={"closure": "src"}) is None

    def test_g4t_ec_10_capabilities_without_a_cache_entry_always_run(
        self, tmp_path: Path
    ) -> None:
        """[G4T-EC-10] Capabilities without a cache entry always run live and leave no record."""
        manifest = _python_manifest(
            cache=None, epic=("architecture", "test", "coverage")
        )
        repo = _cache_repo(tmp_path / "repo", manifest)

        _run(repo, "epic")
        _run(repo, "epic")

        assert _marker_lines(repo, "test") == 2
        assert _marker_lines(repo, "coverage") == 2
        assert not _cache_dir(repo).exists()

    @pytest.mark.parametrize("stack", ALL_STACKS)
    def test_g4t_ec_10_malformed_capability_cache_is_rejected_by_every_validator(
        self, stack: str
    ) -> None:
        """[G4T-EC-10] Every stack validator and schema handles the capability_cache declaration."""
        validate = _stack_validator(stack)
        schema_path = (
            SKILLS_DIR
            / f"{stack}-quality-check"
            / "resources"
            / "schemas"
            / f"{stack}-quality.schema.json"
        )
        properties = json.loads(schema_path.read_text(encoding="utf-8"))["properties"]
        order = list(properties)
        assert order.index("capability_cache") == order.index("heavy_capabilities") + 1
        entry_schema = properties["capability_cache"]["additionalProperties"]
        assert entry_schema["additionalProperties"] is False
        assert entry_schema["required"] == ["closure"]
        assert set(entry_schema["properties"]) == {
            "closure",
            "artifacts",
            "required_outputs",
            "key_commands",
        }

        valid = _minimal_stack_manifest(stack)
        valid["capability_cache"] = {
            "coverage": {
                "closure": ["src"],
                "artifacts": ["build/cov.xml"],
                "key_commands": [["git", "--version"]],
            }
        }
        accepted = validate(valid, "epic")
        assert accepted["status"] == "PASS", accepted
        assert accepted["findings"] == []

        for bad in MALFORMED_CAPABILITY_CACHES:
            manifest = _minimal_stack_manifest(stack)
            manifest["capability_cache"] = bad
            result = validate(manifest, "epic")
            cache_findings = [
                f for f in result["findings"] if f["code"] == "invalid_capability_cache"
            ]
            assert result["status"] == "BLOCKED", bad
            assert cache_findings, bad
            assert all(
                f["field"].startswith("capability_cache") for f in cache_findings
            )

    @pytest.mark.parametrize("stack", ALL_STACKS)
    @pytest.mark.parametrize(
        "closure",
        ["src/*.py", "src/app.?y", "src/[ab].py", ":(glob)src/**", ":!src/app.py"],
    )
    def test_g4t_ec_10_glob_and_pathspec_closures_are_rejected_by_every_validator(
        self, stack: str, closure: str
    ) -> None:
        """[G4T-EC-10] A closure entry holding a glob character or starting with a colon is rejected by every stack validator."""
        manifest = _minimal_stack_manifest(stack)
        manifest["capability_cache"] = {"coverage": {"closure": ["src", closure]}}

        result = _stack_validator(stack)(manifest, "epic")

        cache_findings = [
            f for f in result["findings"] if f["code"] == "invalid_capability_cache"
        ]
        assert result["status"] == "BLOCKED"
        assert [f["field"] for f in cache_findings] == [
            "capability_cache.coverage.closure[1]"
        ]
        assert closure in cache_findings[0]["message"]

    def test_g4t_st_05_release_profile_never_reads_the_cache(
        self, tmp_path: Path
    ) -> None:
        """[G4T-ST-05] Profile release never reads the cache and refreshes the record."""
        repo = _cached_after_first_run(tmp_path / "repo")
        before = datetime.fromisoformat(_record(repo)["recorded_at"])

        _, result = _run(repo, "release")

        assert _marker_lines(repo, "coverage") == 2
        assert not _is_hit(_coverage_check(result))
        assert datetime.fromisoformat(_record(repo)["recorded_at"]) > before

    def test_g4t_st_05_engine_reads_only_for_pr_and_epic(self, tmp_path: Path) -> None:
        """[G4T-ST-05] Only the pr and epic profiles may read the cache; every other profile is bypassed."""
        repo = _artifact_repo(tmp_path / "repo")
        _store(repo)

        outcomes = {p: _lookup(repo, profile=p) for p in ALL_PROFILES}

        assert _engine().CACHE_READ_PROFILES == frozenset({"pr", "epic"})
        assert [p for p, o in outcomes.items() if o["hit"]] == ["pr", "epic"]
        for profile in ("scheduled", "release"):
            assert outcomes[profile] == {
                "hit": False,
                "reason": "profile_bypass",
                "head_sha": "",
                "duration": 0.0,
            }

    def test_g4t_ar_03_dirty_closure_bypasses_the_cache(self, tmp_path: Path) -> None:
        """[G4T-AR-03] A dirty closure bypasses the cache in both directions."""
        repo = _cached_after_first_run(tmp_path / "repo")
        before = _record_path(repo).read_bytes()
        (repo / "src" / "app.py").write_text("VALUE = 99\n")

        _, result = _run(repo, "epic")

        check = _coverage_check(result)
        assert _marker_lines(repo, "coverage") == 2
        assert not _is_hit(check)
        assert "cache_skipped: dirty_closure" in check["summary"]
        assert _record_path(repo).read_bytes() == before

    @pytest.mark.parametrize("flavor", ["python", "web"])
    def test_g4t_ar_03_closure_reverted_during_the_run_is_never_stored(
        self, tmp_path: Path, flavor: str
    ) -> None:
        """[G4T-AR-03] A closure that was dirty at lookup and is clean again when the run ends stores nothing."""
        revert = [
            "import subprocess",
            "subprocess.run(['git', 'checkout', '--', 'src/app.py'], check=True)",
        ]
        repo = _hooked_coverage_repo(tmp_path / "repo", flavor, revert)
        profile = PROFILE_BY_FLAVOR[flavor]
        (repo / "src" / "app.py").write_text("VALUE = 99\n")

        proc, result = _run(repo, profile)

        check = _coverage_check(result, PROVIDER_BY_FLAVOR[flavor])
        assert proc.returncode == 0
        assert "cache_skipped: dirty_closure" in check["summary"]
        assert _git(repo, "status", "--porcelain", "--", "src") == ""
        assert not _cache_dir(repo).exists()

        proc, result = _run(repo, profile)

        assert proc.returncode == 0
        assert _marker_lines(repo, "coverage") == 2
        assert not _is_hit(_coverage_check(result, PROVIDER_BY_FLAVOR[flavor]))
        assert list(_cache_dir(repo).glob("*.json"))

    @pytest.mark.parametrize(
        ("flavor", "profile"), [("python", "release"), ("web", "scheduled")]
    )
    def test_g4t_ar_03_bypassing_profile_never_stores_a_closure_dirty_at_the_start(
        self, tmp_path: Path, flavor: str, profile: str
    ) -> None:
        """[G4T-AR-03] A bypassing profile stores nothing for a closure that was dirty when the run started."""
        revert = [
            "import subprocess",
            "subprocess.run(['git', 'checkout', '--', 'src/app.py'], check=True)",
        ]
        repo = _hooked_coverage_repo(tmp_path / "repo", flavor, revert)
        provider_id = PROVIDER_BY_FLAVOR[flavor]
        (repo / "src" / "app.py").write_text("VALUE = 99\n")

        proc, result = _run(repo, profile)

        assert proc.returncode == 0
        assert _marker_lines(repo, "coverage") == 1
        assert _coverage_check(result, provider_id)["status"] == "PASS"
        assert _git(repo, "status", "--porcelain", "--", "src") == ""
        assert not _cache_dir(repo).exists()

        proc, result = _run(repo, profile)

        assert proc.returncode == 0
        assert _marker_lines(repo, "coverage") == 2
        assert not _is_hit(_coverage_check(result, provider_id))
        assert list(_cache_dir(repo).glob("*.json"))

    @pytest.mark.parametrize("flavor", ["python", "web"])
    def test_g4t_ar_03_commit_made_during_the_run_is_never_stored(
        self, tmp_path: Path, flavor: str
    ) -> None:
        """[G4T-AR-03] A commit to the closure made while the capability runs stores nothing under the new head."""
        commit = [
            "import subprocess",
            "pathlib.Path('src/app.py').write_text('VALUE = 2\\n')",
            "subprocess.run(['git', 'add', 'src/app.py'], check=False)",
            "subprocess.run(['git', '-c', 'user.name=Test Engineer', '-c', 'user.email=test@example.com', '-c', 'commit.gpgsign=false', 'commit', '-q', '-m', 'Drift'], check=False)",
        ]
        repo = _hooked_coverage_repo(tmp_path / "repo", flavor, commit)
        profile = PROFILE_BY_FLAVOR[flavor]
        initial_head = _head(repo)

        proc, _ = _run(repo, profile)

        assert _head(repo) != initial_head
        assert proc.returncode != 0
        assert not _cache_dir(repo).exists()

        proc, result = _run(repo, profile)

        assert proc.returncode == 0
        assert _marker_lines(repo, "coverage") == 2
        assert not _is_hit(_coverage_check(result, PROVIDER_BY_FLAVOR[flavor]))

    def test_g4t_ar_03_engine_treats_untracked_and_unreadable_closures_as_dirty(
        self, tmp_path: Path
    ) -> None:
        """[G4T-AR-03] An untracked file in the closure is dirty; a closure git cannot read is no cache."""
        repo = _artifact_repo(tmp_path / "repo")
        (repo / "src" / "new.py").write_text("NEW = 1\n")

        assert _lookup(repo)["reason"] == "dirty_closure"
        assert _store(repo) == {"stored": False, "reason": "dirty_closure"}
        assert not _cache_dir(repo).exists()

        bogus = {"closure": [":(bogus"], "artifacts": []}
        assert _lookup(repo, bogus)["reason"] == "no_git"
        assert _store(repo, bogus) == {"stored": False, "reason": "no_git"}

    @pytest.mark.parametrize("closure", ["no_such_dir", "build"])
    def test_g4t_ar_03_closure_that_does_not_resolve_at_head_is_never_cached(
        self, tmp_path: Path, closure: str
    ) -> None:
        """[G4T-AR-03] A closure path missing from HEAD, or git-ignored, yields no key, so the command runs every time and nothing is stored."""
        manifest = _python_manifest(cache={**CACHE_ENTRY, "closure": [closure]})
        repo = _cache_repo(tmp_path / "repo", manifest)

        _run(repo, "epic")
        proc, result = _run(repo, "epic")

        assert proc.returncode == 0
        assert _marker_lines(repo, "coverage") == 2
        assert not _is_hit(_coverage_check(result))
        assert not _cache_dir(repo).exists()
        entry = {"closure": [closure], "artifacts": ["build/cov.xml"]}
        assert (
            _engine().compute_key(repo, entry, ["tool"], "main", uses_base_ref=False)
            is None
        )
        assert _lookup(repo, entry)["reason"] == "key_unavailable"
        assert _store(repo, entry) == {"stored": False, "reason": "key_unavailable"}

    def test_g4t_ar_04_failed_run_is_never_stored(self, tmp_path: Path) -> None:
        """[G4T-AR-04] Only a passing live run is stored."""
        repo = _cache_repo(tmp_path / "repo", _python_manifest(coverage_exit=1))

        _run(repo, "epic")
        proc, _ = _run(repo, "epic")

        assert proc.returncode == 1
        assert _marker_lines(repo, "coverage") == 2
        assert not _record_path(repo).exists()
        assert not _cache_dir(repo).exists()

    def test_g4t_ar_04_engine_refuses_runs_that_cannot_be_trusted(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[G4T-AR-04] A missing artifact, an unusable key, no git, no commit or a failing cache directory stores nothing."""
        repo = _plain_repo(tmp_path / "repo")
        monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
        plain = tmp_path / "plain"
        plain.mkdir()
        empty = tmp_path / "empty"
        empty.mkdir()
        _git(empty, "init", "-q", "-b", "main")
        failing = [[sys.executable, "-c", "raise SystemExit(1)"]]

        assert _store(repo) == {"stored": False, "reason": "artifact_missing"}
        assert _store(repo, {**CACHE_ENTRY, "key_commands": failing}) == {
            "stored": False,
            "reason": "key_unavailable",
        }
        assert _store(plain) == {"stored": False, "reason": "no_git"}
        assert _store(empty, {"closure": ["src"]}) == {
            "stored": False,
            "reason": "key_unavailable",
        }

        (repo / "build").mkdir()
        (repo / "build" / "cov.xml").write_text("original")
        _cache_dir(repo).parent.write_text("not a directory")
        assert _store(repo) == {"stored": False, "reason": "write_failed"}

    def test_g4t_ar_05_engine_never_touches_paths_outside_the_repository(
        self, tmp_path: Path
    ) -> None:
        """[G4T-AR-05] The cache engine never reads or writes outside the repository and its git common directory."""
        repo = _plain_repo(tmp_path / "repo")
        outside = tmp_path / "outside"
        outside.mkdir()
        (tmp_path / "escape.txt").write_text("sentinel")
        (repo / "link").symlink_to(outside)

        for artifacts in (
            ["../escape.txt"],
            ["/abs/escape.txt"],
            ["link/out.txt"],
            [""],
        ):
            entry = {"closure": ["src"], "artifacts": artifacts}
            looked_up = _lookup(repo, entry)
            assert looked_up["hit"] is False, artifacts
            assert looked_up["reason"] == "unsafe_artifact_path", artifacts
            assert _store(repo, entry) == {
                "stored": False,
                "reason": "unsafe_artifact_path",
            }

        assert (tmp_path / "escape.txt").read_text() == "sentinel"
        assert list(outside.iterdir()) == []
        assert not _cache_dir(repo).exists()

    def test_g4t_ar_05_engine_refuses_names_that_are_not_one_path_segment(
        self, tmp_path: Path
    ) -> None:
        """[G4T-AR-05] A provider id or capability that could steer a cache path outside the cache root is refused before any disk access."""
        repo = _artifact_repo(tmp_path / "repo")
        engine = _engine()
        names = [
            ("../x", "coverage"),
            ("prov", "../../../../tmp/x"),
            ("a/b", "coverage"),
            ("prov", ".."),
            (".", "coverage"),
            ("", "coverage"),
        ]

        for provider_id, capability in names:
            looked_up = engine.lookup(
                repo,
                provider_id,
                capability,
                CACHE_ENTRY,
                ["tool"],
                "main",
                "epic",
                uses_base_ref=False,
            )
            stored = engine.store(
                repo,
                provider_id,
                capability,
                CACHE_ENTRY,
                ["tool"],
                "main",
                1.0,
                uses_base_ref=False,
            )
            assert looked_up["hit"] is False, (provider_id, capability)
            assert looked_up["reason"] == "unsafe_artifact_path", (
                provider_id,
                capability,
            )
            assert stored == {"stored": False, "reason": "unsafe_artifact_path"}

        assert not _cache_dir(repo).parent.exists()

    def test_g4t_fr_04_corrupt_record_falls_back_to_a_live_run(
        self, tmp_path: Path
    ) -> None:
        """[G4T-FR-04] A corrupt cache record falls back to a live run."""
        repo = _cached_after_first_run(tmp_path / "repo")
        _record_path(repo).write_bytes(b"{not json")

        proc, result = _run(repo, "epic")

        check = _coverage_check(result)
        assert proc.returncode == 0
        assert _marker_lines(repo, "coverage") == 2
        assert check["status"] == "PASS"
        assert not _is_hit(check)
        assert re.fullmatch(r"[0-9a-f]{64}", _record(repo)["key"])

    def test_g4t_fr_04_engine_classifies_every_malformed_record_as_corrupt(
        self, tmp_path: Path
    ) -> None:
        """[G4T-FR-04] Records that are not JSON, not an object or lacking a field are corrupt; a foreign key is a mismatch."""
        repo = _artifact_repo(tmp_path / "repo")
        _store(repo, duration=2.0)
        path = _engine_record(repo)
        good = json.loads(path.read_text())
        corrupt: list[Any] = [
            [1, 2],
            {**good, "schema_version": 99},
            {**good, "key": 7},
            {**good, "head_sha": ""},
            {**good, "duration": "slow"},
            {**good, "duration": True},
            {k: v for k, v in good.items() if k != "key"},
            {k: v for k, v in good.items() if k != "generation"},
            {**good, "generation": "../escape"},
            {**good, "generation": 7},
            {**good, "artifacts": "build/cov.xml"},
            {**good, "artifacts": [1]},
        ]

        for record in corrupt:
            path.write_text(json.dumps(record))
            assert _lookup(repo)["reason"] == "corrupt_record", record
        path.write_bytes(b"\xff\xfe")
        assert _lookup(repo)["reason"] == "corrupt_record"
        path.write_text(json.dumps({**good, "key": "0" * 64}))
        assert _lookup(repo)["reason"] == "key_mismatch"
        path.unlink()
        assert _lookup(repo)["reason"] == "no_record"

    def test_g4t_fr_05_missing_stored_artifact_is_ignored(self, tmp_path: Path) -> None:
        """[G4T-FR-05] A record whose stored artifact is missing is ignored."""
        repo = _cached_after_first_run(tmp_path / "repo")
        _stored_artifact(repo).unlink()

        _, result = _run(repo, "epic")

        assert _marker_lines(repo, "coverage") == 2
        assert not _is_hit(_coverage_check(result))

    def test_g4t_fr_05_engine_falls_back_when_an_artifact_is_gone_or_cannot_be_restored(
        self, tmp_path: Path
    ) -> None:
        """[G4T-FR-05] A stored artifact that is missing or cannot be copied back is a miss, never a crash."""
        repo = _artifact_repo(tmp_path / "repo")
        _store(repo)
        _engine_artifact(repo).unlink()
        assert _lookup(repo)["reason"] == "artifact_missing"

        _store(repo)
        shutil.rmtree(repo / "build")
        (repo / "build").write_text("a file where the artifact directory belongs")

        assert _lookup(repo) == {
            "hit": False,
            "reason": "artifact_missing",
            "head_sha": "",
            "duration": 0.0,
        }

    def test_g4t_fr_05_engine_cleans_up_when_the_record_cannot_be_replaced(
        self, tmp_path: Path
    ) -> None:
        """[G4T-FR-05] A failure while publishing the record leaves no temporary file and no stored generation, and stores nothing."""
        repo = _artifact_repo(tmp_path / "repo")
        _engine_record(repo).mkdir(parents=True)

        stored = _store(repo)

        assert stored == {"stored": False, "reason": "write_failed"}
        assert not list(_cache_dir(repo).glob(".tmp-*"))
        assert not _engine_record(repo).is_file()
        stored_dir = _cache_dir(repo) / "artifacts" / "prov__coverage"
        assert list(stored_dir.iterdir()) == []

    def test_g4t_fr_04_engine_reports_no_git_and_missing_cache_directory(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[G4T-FR-04] Without git the cache is unavailable, and a repository without a cache has no record."""
        engine = _engine()
        monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
        plain = tmp_path / "plain"
        plain.mkdir()
        repo = _plain_repo(tmp_path / "repo")
        expected = _cache_dir(repo)

        assert engine.cache_root(plain) is None
        assert _lookup(plain)["reason"] == "no_git"
        assert _lookup(repo)["reason"] == "no_record"
        assert engine.cache_root(repo / "src") == expected
        monkeypatch.setenv("PATH", "")
        assert engine.cache_root(repo) is None

    def test_g4t_fr_05_engine_failed_update_leaves_the_previous_run_intact(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[G4T-FR-05] A store that fails part-way publishes nothing: the record still serves the artifacts of the run it describes."""
        repo = _artifact_repo(tmp_path / "repo")
        entry = {"closure": ["src"], "artifacts": ["build/cov.xml", "build/extra.txt"]}
        (repo / "build" / "extra.txt").write_text("old-extra")
        assert _store(repo, entry) == {"stored": True, "reason": "stored"}
        (repo / "src" / "app.py").write_text("VALUE = 2\n")
        _commit_all(repo, "Change closure")
        (repo / "build" / "cov.xml").write_text("new")
        (repo / "build" / "extra.txt").write_text("new-extra")
        real_copyfile = shutil.copyfile

        def fail_on_second(src: Any, dst: Any, **kwargs: Any) -> Any:
            if Path(src).name == "extra.txt":
                raise OSError("disk full")
            return real_copyfile(src, dst, **kwargs)

        with monkeypatch.context() as patched:
            patched.setattr(shutil, "copyfile", fail_on_second)
            failed = _store(repo, entry)
        _git(repo, "reset", "-q", "--hard", "HEAD~1")
        shutil.rmtree(repo / "build")
        served = _lookup(repo, entry)

        assert failed == {"stored": False, "reason": "write_failed"}
        assert served["hit"] is True
        assert (repo / "build" / "cov.xml").read_text() == "original"
        assert (repo / "build" / "extra.txt").read_text() == "old-extra"
        assert (
            len(list((_cache_dir(repo) / "artifacts" / "prov__coverage").iterdir()))
            == 1
        )

    def test_g4t_fr_05_engine_replaces_the_previous_run_without_leftovers(
        self, tmp_path: Path
    ) -> None:
        """[G4T-FR-05] A successful store leaves exactly one set of stored artifacts behind, whatever else the directory held."""
        repo = _artifact_repo(tmp_path / "repo")
        stored_dir = _cache_dir(repo) / "artifacts" / "prov__coverage"

        for content in ("one", "two", "three"):
            (repo / "build" / "cov.xml").write_text(content)
            assert _store(repo)["stored"] is True
            if content == "one":
                (stored_dir / "stray.txt").write_text("leftover file")
                (stored_dir / "build").mkdir()
        shutil.rmtree(repo / "build")

        assert _lookup(repo)["hit"] is True
        assert (repo / "build" / "cov.xml").read_text() == "three"
        generation = json.loads(_engine_record(repo).read_text())["generation"]
        assert [p.name for p in stored_dir.iterdir()] == [generation]

    def test_g4t_fr_05_engine_never_serves_artifacts_the_record_does_not_list(
        self, tmp_path: Path
    ) -> None:
        """[G4T-FR-05] A declaration that grew is a miss, never completed with leftovers of an older run; one that shrank is served."""
        repo = _artifact_repo(tmp_path / "repo")
        wide = {"closure": ["src"], "artifacts": ["build/cov.xml", "build/extra.txt"]}
        narrow = {"closure": ["src"], "artifacts": ["build/cov.xml"]}
        (repo / "build" / "extra.txt").write_text("stale")
        assert _store(repo, wide)["stored"] is True
        (repo / "src" / "app.py").write_text("VALUE = 2\n")
        _commit_all(repo, "Change closure")
        (repo / "build" / "cov.xml").write_text("fresh")
        assert _store(repo, narrow)["stored"] is True
        shutil.rmtree(repo / "build")

        grown = _lookup(repo, wide)

        assert grown == {
            "hit": False,
            "reason": "artifact_missing",
            "head_sha": "",
            "duration": 0.0,
        }
        assert not (repo / "build").exists()

        (repo / "build").mkdir()
        (repo / "build" / "cov.xml").write_text("fresher")
        (repo / "build" / "extra.txt").write_text("fresher-extra")
        assert _store(repo, wide)["stored"] is True
        shutil.rmtree(repo / "build")

        shrunk = _lookup(repo, narrow)

        assert shrunk["hit"] is True
        assert (repo / "build" / "cov.xml").read_text() == "fresher"
        assert not (repo / "build" / "extra.txt").exists()

    def test_g4t_ar_04_engine_refuses_a_key_that_changed_since_the_run_started(
        self, tmp_path: Path
    ) -> None:
        """[G4T-AR-04] A passing run is stored only under the key captured before it started."""
        repo = _artifact_repo(tmp_path / "repo")
        probe = [sys.executable, "-c", "print(open('toolchain.txt').read())"]
        entry = {**CACHE_ENTRY, "key_commands": [probe]}
        (repo / "toolchain.txt").write_text("1")
        started = _engine().compute_key(
            repo, entry, ["tool"], "main", uses_base_ref=False
        )
        (repo / "toolchain.txt").write_text("2")

        refused = _store(repo, entry, expected_key=started)

        assert refused == {"stored": False, "reason": "key_changed"}
        assert not _cache_dir(repo).exists()
        assert _lookup(repo, entry)["reason"] == "no_record"
        current = _engine().compute_key(
            repo, entry, ["tool"], "main", uses_base_ref=False
        )
        assert _store(repo, entry, expected_key=current)["stored"] is True
        assert _lookup(repo, entry)["hit"] is True

    @pytest.mark.parametrize("flavor", ["python", "web"])
    def test_g4t_ar_04_key_changed_during_the_run_is_never_stored(
        self, tmp_path: Path, flavor: str
    ) -> None:
        """[G4T-AR-04] A run whose key inputs changed while it executed stores nothing, so the next run executes instead of serving an untested key."""
        probe = [sys.executable, "-c", "print(open('toolchain.txt').read())"]
        bump = ["pathlib.Path('toolchain.txt').write_text('2')"]
        repo = _hooked_coverage_repo(
            tmp_path / "repo", flavor, bump, {**CACHE_ENTRY, "key_commands": [probe]}
        )
        (repo / "toolchain.txt").write_text("1")
        profile = PROFILE_BY_FLAVOR[flavor]
        provider_id = PROVIDER_BY_FLAVOR[flavor]

        proc, _ = _run(repo, profile)

        assert proc.returncode == 0
        assert _marker_lines(repo, "coverage") == 1
        assert not _cache_dir(repo).exists()

        proc, result = _run(repo, profile)

        assert proc.returncode == 0
        assert _marker_lines(repo, "coverage") == 2
        assert not _is_hit(_coverage_check(result, provider_id))
        assert list(_cache_dir(repo).glob("*.json"))

        _, result = _run(repo, profile)

        assert _marker_lines(repo, "coverage") == 2
        assert _is_hit(_coverage_check(result, provider_id))

    def test_g4t_hp_09_engine_keeps_permission_bits_and_refreshes_mtime(
        self, tmp_path: Path
    ) -> None:
        """[G4T-HP-09] A stored executable comes back executable and private files stay private, each with a fresh mtime."""
        repo = _artifact_repo(tmp_path / "repo")
        tool = repo / "build" / "tool.sh"
        notes = repo / "build" / "notes.txt"
        tool.write_text("#!/bin/sh\n")
        notes.write_text("private")
        tool.chmod(0o755)
        notes.chmod(0o600)
        year_2000 = 946684800
        os.utime(tool, (year_2000, year_2000))
        entry = {**CACHE_ENTRY, "artifacts": ["build/tool.sh", "build/notes.txt"]}
        assert _store(repo, entry)["stored"] is True
        shutil.rmtree(repo / "build")

        assert _lookup(repo, entry)["hit"] is True

        assert tool.stat().st_mode & 0o777 == 0o755
        assert notes.stat().st_mode & 0o777 == 0o600
        assert tool.stat().st_mtime > year_2000 + 86400
        tool.chmod(0o444)
        assert _lookup(repo, entry)["hit"] is True
        assert tool.stat().st_mode & 0o777 == 0o755

    def test_g4t_hp_10_worktree_restores_an_executable_artifact(
        self, tmp_path: Path
    ) -> None:
        """[G4T-HP-10] An artifact the capability made executable is executable in a linked worktree served from the cache."""
        chmod = ["import os", "os.chmod('build/cov.xml', 0o755)"]
        repo = _hooked_coverage_repo(tmp_path / "repo", "python", chmod)
        _run(repo, "epic")
        linked = tmp_path / "linked"
        _git(repo, "worktree", "add", "-q", "--detach", str(linked), "HEAD")

        proc, result = _run(linked, "epic")

        assert proc.returncode == 0
        assert _is_hit(_coverage_check(result))
        assert (linked / "build" / "cov.xml").stat().st_mode & 0o777 == 0o755
