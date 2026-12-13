# Fix plan — cross-model review round 1, epic `verification_integrity`

## Context

Codex reviewed candidate `9fdcc427` against `main` and reported two `Important` findings. Role 2.1 checked both against HEAD `e8ba3390` and the approved design and found both `Valid`. Task reviewers left four observations open. One of them (A) is fixed here; B, C and D go to the Gate 5 report. The plan makes three commits, one per fix, on branch `epic/verification_integrity` in the epic worktree, applied in the order below.

Rules for every fix:

- Every task is done. Do not reopen a task, re-record evidence or edit any file under `.devtool/`. That covers the Verification tables, the Definition of Done lists, the `Allowed files` lists, the HLD and the scenarios.
- Touch only the files the fix names. No new test file is added, so `scripts/verify.sh` needs no new entry.
- Give added tests plain descriptive names and docstrings with no bracketed scenario ID.
- Do not weaken or delete any assertion except the loop that Fix 3 replaces.
- Write the regression test first and run it. It must fail before the code change, for the reason stated. If it passes before the change, do not make the change: remove the test and report `<fix>: not reproduced`.
- Run only the Tier 1 commands listed for the fix. If `ruff format --check` reports a diff, run `ruff format` on the same files and run the check again. Do not run pytest across the whole repository or `scripts/verify.sh`.
- Commit message: the given title, a blank line, then the given bullets. Add no trailer lines (`Co-Authored-By:`, `Generated with` or tool attribution). Never run `git push`.

## Fix 1 — module wiring reads only top-level `mod` declarations in code

Finding 1 (Important), `skills/dev-implementation/resources/scripts/proof_revert.py:234-245`. `_rewire_modules` runs `_MOD_DECLARATION_RE` over raw text. A `mod ghost;` line inside a block comment, a string or raw string literal, or an inline `mod outer { ... }` block therefore gets re-appended to the end of the reverted file whenever `ghost.rs` sits next to it. The revert build then fails with exit 101 and its tests did run, so `prove_epic_tests.classify` returns `PROVEN` for a test that does not depend on the change.

Files:

- `skills/dev-implementation/resources/scripts/proof_revert.py`
- `tests/test_vint_proof_revert_integration.py`

Change in `proof_revert.py`:

1. Add this function directly above `_rewire_modules`. It reuses the registry's existing masker, `_stack_lifecycle_registry._mask_rust_non_code`. The masker blanks comments and literals and keeps every offset and newline. Other kit scripts already call private registry helpers this way, for example `registry._glob_matches` in `check_task_contract.py`.

```python
def _top_level_declarations(text: str) -> list[re.Match[str]] | None:
    """`mod x;` declarations in code outside every `{}` block; None when `text` cannot be masked."""
    masked = registry._mask_rust_non_code(text)
    if masked is None:
        return None
    return [
        found
        for found in _MOD_DECLARATION_RE.finditer(masked)
        if masked.count("{", 0, found.start()) == masked.count("}", 0, found.start())
    ]
```

2. In `_rewire_modules`, keep the `if not target.is_file(): return` guard and replace what follows it, from `base_bytes = ...` through the closing `]` of `lines` (current lines 233-245):

```python
    base_bytes = _base_bytes(worktree, merge_base, path) or b""
    base = _top_level_declarations(base_bytes.decode("utf-8", "surrogateescape"))
    head = _top_level_declarations(head_production)
    if base is None or head is None:
        return
    base_names = {found.group("name") for found in base}
    lines = [
        found.group("decl") + "\n"
        for found in head
        if found.group("name") not in base_names
        and _module_file_exists(worktree, path, found.group("name"))
    ]
```

Keep the trailing `if lines:` block unchanged. When either text has an unclosed comment or literal, nothing is appended. A missing declaration can only leave a module unbuilt, which the classifier reports as `UNPROVABLE` ("tests removed with the code"), never as `PROVEN`. Change nothing else: `_MOD_DECLARATION_RE`, the module docstring and `_module_file_exists` stay as they are.

Regression test: add it to `tests/test_vint_proof_revert_integration.py` directly after `test_vint_hp_07_wiring_is_appended_after_a_kept_test_module`.

```python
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
```

Before the fix, the first four cases fail because `src/lib.rs` ends with an extra `mod ghost;`. The `code-after-comment` case fails because both `mod ghost;` and `pub mod ghost;` are appended, which is a duplicate declaration. After the fix, all five pass, and the existing `test_vint_hp_07_*` wiring tests pass unchanged.

Tier 1 commands:

```bash
python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_proof_revert_integration.py tests/test_vint_rust_routing_globs_integration.py tests/test_vint_prove_reuse_and_faults_integration.py
ruff check skills/dev-implementation/resources/scripts/proof_revert.py tests/test_vint_proof_revert_integration.py
ruff format --check skills/dev-implementation/resources/scripts/proof_revert.py tests/test_vint_proof_revert_integration.py
mypy skills/dev-implementation/resources/scripts/proof_revert.py tests/test_vint_proof_revert_integration.py --ignore-missing-imports --follow-imports=silent
```

Commit:

```text
[VERIFICATION_INTEGRITY] Fix module wiring that read declarations in comments and literals

- Extract mod declarations from masked code at brace depth 0 only
- Append nothing when either side cannot be masked
- Add regression cases for comments, literals, raw strings and inner blocks
```

## Fix 2 — a reverted path is read as a literal path, not a pathspec

Open item A, `skills/dev-implementation/resources/scripts/proof_revert.py:174`. `git checkout <merge_base> -- <path>` reads `<path>` as a pathspec. A path that contains `[`, `]`, `*` or `?`, such as `app/[slug]/page.tsx`, matches its own file exactly and also every merge-base path that the glob matches. A sibling that should stay at HEAD, such as a kept manifest or a test, can then be reverted. That can break the revert build and produce a false `PROVEN`.

Files: the same two files as Fix 1.

Change in `proof_revert.py`, in `_restore_default`:

```diff
-        _git(worktree, "checkout", merge_base, "--", path)
+        _git(worktree, "--literal-pathspecs", "checkout", merge_base, "--", path)
```

Change nothing else. `git show <rev>:<path>`, `git cat-file -e <rev>:<path>` and the `-z` diff already treat paths literally.

Regression test: add it to `tests/test_vint_proof_revert_integration.py` directly after `test_vint_ec_04_default_adapter_restores_existing_paths_and_removes_added_ones`.

```python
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
```

`pyproject.toml` is in the built-in python `proof_keep_globs`, so it is kept; `[pq]yproject.toml` is not. Before the fix, the last assertion fails because `pyproject.toml` holds `base\n`. After the fix, the test passes.

Tier 1 commands: the four commands of Fix 1.

Commit:

```text
[VERIFICATION_INTEGRITY] Fix revert of a path whose name holds glob characters

- Restore merge-base paths with --literal-pathspecs
- Add a regression case where a glob-like name would match a kept manifest
```

## Fix 3 — the manifest test no longer reads this host's PATH

Finding 2 (Important), `tests/test_vint_runner_fixtures.py:100-102`. The test compares the committed `MANIFEST.json` with `shutil.which` on the machine that runs the test. The manifest records the capture host, which per SE-08 had neither Gradle nor Vitest. The test therefore fails wherever `gradle` or `vitest` is installed, although no fixture needs either. The file is part of the HLD's `Integration results:` command, so on such a host it fails Gate 4. The capture rule from Task 01 lists a program under `unavailable` when `shutil.which` does not find it. That rule belongs to `vint_capture_runner_output.main`, so it is tested there, with controlled inputs.

Files: `tests/test_vint_runner_fixtures.py` only. Do not edit `tests/vint_capture_runner_output.py` or any fixture.

Change 1: edit `test_vint_manifest_lists_every_fixture_and_every_unavailable_runner` (lines 91-102).

- Keep its name and its first seven assertions (lines 93-99).
- Add the decorator, the parameters, the docstring and the `monkeypatch` call shown below.
- Replace the final `for program in capture.UNAVAILABLE_PROGRAMS:` loop (lines 100-102) with the four assertions shown below.

```python
@pytest.mark.parametrize(
    "on_path", [False, True], ids=["runners-not-on-path", "runners-on-path"]
)
def test_vint_manifest_lists_every_fixture_and_every_unavailable_runner(
    monkeypatch: pytest.MonkeyPatch, on_path: bool
) -> None:
    """The committed manifest is checked on its own: this host's PATH changes nothing."""
    monkeypatch.setattr(
        shutil, "which", lambda name, *args, **kwargs: f"/bin/{name}" if on_path else None
    )
    manifest = json.loads((FIXTURES / "MANIFEST.json").read_text(encoding="utf-8"))
    # ... lines 93-99 unchanged ...
    unavailable = [e["runner"] for e in manifest["unavailable"]]
    optional = {case.runner for case in capture.CASES if not case.required}
    assert len(unavailable) == len(set(unavailable))
    assert set(capture.UNAVAILABLE_PROGRAMS) <= set(unavailable)
    assert set(unavailable) <= set(capture.UNAVAILABLE_PROGRAMS) | optional
    assert set(unavailable).isdisjoint(e["runner"] for e in manifest["fixtures"])
```

The committed manifest must still list `gradle` and `vitest`, the two runners it never captured. Only the dependence on the current host moves to Change 2. Before the change, the `runners-on-path` case fails with `AssertionError` in the old loop, which is the reviewer's reproduction. After the change, both cases pass.

Change 2: add this test directly after the one above.

```python
@pytest.mark.parametrize(
    ("missing", "listed"),
    [
        pytest.param({"gradle", "vitest"}, ["gradle", "vitest"], id="both-missing"),
        pytest.param({"vitest"}, ["vitest"], id="one-missing"),
        pytest.param(set(), [], id="both-on-path"),
    ],
)
def test_vint_capture_lists_a_program_as_unavailable_only_when_it_is_not_on_path(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    missing: set[str],
    listed: list[str],
) -> None:
    """With no case to run, the unavailable list follows `shutil.which` alone."""
    monkeypatch.setattr(capture, "CASES", ())
    monkeypatch.setattr(
        shutil,
        "which",
        lambda name, *args, **kwargs: None if name in missing else f"/bin/{name}",
    )
    manifest = tmp_path / "out" / "MANIFEST.json"
    summary = tmp_path / "summary.json"
    assert capture.main(["--manifest", str(manifest), "--summary", str(summary)]) == 0
    assert json.loads(manifest.read_text(encoding="utf-8"))["unavailable"] == [
        {"runner": program, "reason": "not found on PATH"} for program in listed
    ]
```

This test checks, in both directions, the rule the old loop was meant to check: a program is listed exactly when `shutil.which` does not find it. It does so against `main` as implemented in `tests/vint_capture_runner_output.py:393-397`, and it runs no real runner. It passes both before and after the change. The regression proof for Fix 3 is the `runners-on-path` case of Change 1.

Tier 1 commands:

```bash
python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_runner_fixtures.py
ruff check tests/test_vint_runner_fixtures.py
ruff format --check tests/test_vint_runner_fixtures.py
mypy tests/test_vint_runner_fixtures.py --ignore-missing-imports --follow-imports=silent
```

Commit:

```text
[VERIFICATION_INTEGRITY] Fix manifest test that compared fixtures with this host's PATH

- Check the committed manifest without reading PATH
- Test the capture script's unavailable list with a patched shutil.which
```

## Not in this plan

Items B, C and D are deferred to Role 1.0 at Gate 5:

- B: the review dirty check and a wholly untracked `build/` directory.
- C: built-in keep globs with a `/` match only from the repository root.
- D: two sentences in the Rust measurement report.

Do not touch `run_external_review.py`, `_stack_lifecycle_registry.py` or anything under `docs/`.

## Return

For each fix, return:

- the commit SHA;
- the failure line the regression test printed before the code change (for Fix 3, from the `runners-on-path` case);
- the exit code and the pass count of each Tier 1 command.

Report `not reproduced` for any fix whose regression test passed before the change.
