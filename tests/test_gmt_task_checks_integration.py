"""Tier C tests of the design checks that warn early and do not fail wrongly (Unit 6)."""

from __future__ import annotations

import re
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import SimpleNamespace

import pytest
import vint_support

import dtrp_support as ds

ALPHA, BETA, GAMMA = ds.STEMS
LOST = "is run here but by no TIER-C row"
RULES = "tests/test_rules.py"
INTEGRATION = "tests/test_demo_integration.py"
RUN_RULES = f"python3 -m pytest -q {RULES}"
TIER_C = "python3 -m pytest -q --junitxml=build/test-results/int.xml"
PLAYWRIGHT = "npx --no-install playwright test"


@pytest.fixture(autouse=True)
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    for name in ("HOME", "REAL_HOME"):
        monkeypatch.setenv(name, str(home))


def design_check(repo: Path, *options: str) -> subprocess.CompletedProcess[str]:
    return vint_support.run_script(
        "check_task_contract.py",
        "--design",
        *options,
        "--hld",
        f"{ds.EPIC_PATH}/{ds.EPIC}.md",
        "--tasks",
        *(f"{ds.EPIC_PATH}/{stem}.md" for stem in ds.STEMS),
        cwd=repo,
    )


def with_rows(
    text: str,
    red: str,
    green: str,
    static: Sequence[str],
    tier_c: str = "python3 tool.py int",
) -> str:
    """The fixture task with its Verification rows replaced."""
    rows = [
        f"| V1 | RED | `{red}` | exit 1 | — |",
        f"| V2 | GREEN | `{green}` | exit 0 | — |",
        *(
            f"| V{n} | TIER-B | `{command}` | exit 0 | — |"
            for n, command in enumerate(static, start=3)
        ),
        f"| V9 | TIER-C | `{tier_c}` | exit 0; results build/test-results/int.xml | — |",
    ]
    changed, found = re.subn(
        r"(\|----\|.*\n)(?:\| V.*\n)+",
        lambda m: m[1] + "\n".join(rows) + "\n",
        text,
    )
    assert found == 1
    return changed.replace("(V2, V3, V4, V5)", "(V2, V3, V9)")


def rules_task(
    *,
    covers: Sequence[str] = ("DEMO-HP-01", "DEMO-HP-02"),
    allowed: Sequence[str] = (f"{RULES} (new)", f"{INTEGRATION} (new)"),
    run: str = RUN_RULES,
    tier_c: str = INTEGRATION,
) -> str:
    """The first task: a Tier A and a Tier C scenario, a rules file and an integration file."""
    text = ds.task_text(ALPHA, allowed=allowed, mention="Carries LCD-1.")
    steps = "  Given something\n  When something happens\n  Then it passes\n"
    blocks = {
        sid: f"Scenario: [{sid}] [{tier}] Scenario {sid}\n{steps}"
        for sid, tier in ds.SCENARIO_TIERS
    }
    assert blocks["DEMO-HP-01"] in text
    wanted = "\n".join(blocks[sid] for sid in covers)
    text = text.replace(blocks["DEMO-HP-01"], wanted)
    text = text.replace("Covers: DEMO-HP-01\n", f"Covers: {', '.join(covers)}\n")
    files = f"{RULES} {INTEGRATION}"
    return with_rows(
        text,
        run,
        run,
        (f"ruff check {files}", f"mypy {files}"),
        f"{TIER_C} {tier_c}",
    )


def rules_repo(
    root: Path, task: str, base_files: Mapping[str, str] | None = None
) -> Path:
    root.mkdir(exist_ok=True)
    tasks = {**ds.default_tasks(), ALPHA: task}
    return ds.make_design_repo(root, tasks=tasks, base_files=base_files)


def ready_rules_repo(root: Path) -> Path:
    """The demo epic that readiness accepts: each scenario is on one Covers line only.

    The first task takes DEMO-HP-02, so the second covers DEMO-HP-03 and the third nothing.
    """
    tasks = {**ds.default_tasks(), ALPHA: rules_task()}
    tasks[BETA] = (
        tasks[BETA]
        .replace("[Tier C - Integration]", "[Tier A - Unit]")
        .replace("DEMO-HP-02", "DEMO-HP-03")
    )
    tasks[GAMMA] = re.sub(
        r"Covers: DEMO-HP-03\n\n|```gherkin\n.*?```\n",
        "",
        tasks[GAMMA],
        flags=re.DOTALL,
    )
    hld = ds.feature_hld().replace(
        "python3 tool.py int ->", "python3 -m pytest tests/ ->"
    )
    return ds.make_design_repo(root, tasks=tasks, hld=hld)


def as_done(text: str) -> str:
    """The task with the status done and its Definition of Done ticked."""
    return text.replace('status: "todo"', 'status: "done"').replace("- [ ]", "- [x]")


def test_gmt_hp_07_the_design_check_names_a_test_file_whose_ids_never_reach_a_tier_c_report(
    tmp_path: Path,
) -> None:
    """[GMT-HP-07] [Tier C - Integration] the design check names a test file whose ids never reach a TIER-C report."""
    repo = ready_rules_repo(tmp_path)
    warning = (
        f"warning: {ALPHA}:V1: {RULES} {LOST}, and scenario ids count only from "
        "TIER-C reports; run it in a TIER-C row or give DEMO-HP-01 a test there"
    )

    checked = design_check(repo)
    ready = ds.readiness(repo)

    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert [line for line in checked.stderr.splitlines() if LOST in line] == [warning]
    assert ready.returncode == 0, ready.stdout + ready.stderr
    assert [line for line in ready.stdout.splitlines() if LOST in line] == [
        f"R1 WARN check_task_contract.py --design: {warning}"
    ]


def test_gmt_ec_08_the_warning_about_lost_ids_stays_silent_when_nothing_is_lost(
    tmp_path: Path,
) -> None:
    """[GMT-EC-08] [Tier C - Integration] the warning about lost ids stays silent when nothing is lost."""
    cases: dict[str, tuple[str, dict[str, str]]] = {
        "the TIER-C row also runs the file": (
            rules_task(tier_c=f"{INTEGRATION} {RULES}"),
            {},
        ),
        "the TIER-C row runs its folder": (rules_task(tier_c="tests"), {}),
        "its folder is the whole tree": (rules_task(tier_c="."), {}),
        "its folder is not named": (rules_task(tier_c=""), {}),
        "no Tier A scenario": (rules_task(covers=("DEMO-HP-02",)), {}),
        "no RED or GREEN row runs the file": (
            rules_task(run="python3 tool.py red1"),
            {},
        ),
        "the file is only read": (
            rules_task(allowed=(f"{INTEGRATION} (new)",)).replace(
                "- `README.md` — context note",
                f"- `README.md` — context note\n- `{RULES}` — the rules",
            ),
            {RULES: "def test_rules():\n    assert True\n"},
        ),
        "the task is done": (as_done(rules_task()), {}),
    }

    # A named Cargo target is no run of every file, and an ignored file is not run: warned.
    cargo = rules_task().replace(f"{TIER_C} {INTEGRATION}", "cargo test --test demo")
    ignored = rules_task(tier_c=f"--ignore {RULES} tests")
    for number, task in enumerate((rules_task(), cargo, ignored)):
        control = design_check(rules_repo(tmp_path / f"control{number}", task))
        assert LOST in control.stderr, control.stdout + control.stderr

    for number, (name, (task, base_files)) in enumerate(cases.items()):
        repo = rules_repo(tmp_path / f"case{number}", task, base_files)
        checked = design_check(repo)

        assert checked.returncode in (0, 1), name + checked.stderr
        assert "Result: " in checked.stdout, name + checked.stderr
        assert LOST not in checked.stdout + checked.stderr, name

    contract = vint_support.load_script_module("check_task_contract")
    task_contract = vint_support.load_script_module("task_contract")
    (tmp_path / "table").mkdir()
    table_repo = vint_support.make_repo(tmp_path / "table", {})

    def warned(planned: str, red: str, tier_c: str) -> bool:
        """Whether `planned`, with these two rows, gets the warning."""
        task = (
            f"## Files\n\nAllowed files:\n- `{planned}` (new)\n\nCovers: DEMO-HP-01\n"
        )
        rows = [
            SimpleNamespace(
                id=name,
                phase=phase,
                command=command,
                expect=SimpleNamespace(results=out),
            )
            for name, phase, command, out in (
                ("V1", "RED", red, None),
                ("V9", "TIER-C", tier_c, "build/x.xml"),
            )
        ]
        check = contract.Checker(table_repo)
        entries = task_contract.parse_allowed_files(task)
        contract.warn_ids_outside_tier_c(
            check, ALPHA, task, rows, entries, dict(ds.SCENARIO_TIERS)
        )
        return bool(check.warnings)

    other = "python3 -m pytest -q tests/test_other.py"
    unit = "web/tests/unit/a.test.mjs"
    safe = "python3 scripts/run_safe_node_test.py --cwd web tests/unit/a.test.mjs"
    spec = "e2e/login.spec.ts"
    table = (
        # The same file name in another folder is another file.
        (spec, f"{PLAYWRIGHT} {spec}", "npx vitest run src/login.spec.ts", True),
        # These run the file: a Cargo target, a path in quotes, a target below the folder.
        ("tests/demo.rs", "cargo test --test demo", other, True),
        ("tests/demo.rs", "cargo test --test demo", "cargo test --test demo", False),
        ("tests/test_x.py", "bash -c 'pytest tests/test_x.py'", other, True),
        (unit, safe, other, True),
        (unit, "npx vitest run --root web tests/unit", other, True),
        (unit, safe, "npx vitest run --cwd=web tests/unit", False),
        # A known test runner that names no path runs every file.
        (RULES, RUN_RULES, "cargo nextest run -p x --lib --tests", False),
        (RULES, RUN_RULES, "dart test", False),
        (RULES, RUN_RULES, "./gradlew :app:testDebugUnitTest", False),
        (RULES, RUN_RULES, "xcodebuild test -scheme App", False),
        (RULES, RUN_RULES, "pnpm exec playwright test", False),
        (RULES, RUN_RULES, "npx vitest run --root ./web", False),
        # These run a part only, or are no known test runner.
        (RULES, RUN_RULES, "cargo nextest run -p x --lib", True),
        (RULES, RUN_RULES, "cargo test --doc", True),
        (RULES, RUN_RULES, "python3 tool.py int", True),
        # A left-out file is not run. The next command may run it; a left-out test keeps it.
        (spec, f"{PLAYWRIGHT} {spec}", "npx vitest run --exclude 'e2e/**'", True),
        (RULES, RUN_RULES, f"python3 -m pytest -q --ignore {RULES}", True),
        (RULES, RUN_RULES, f"{RUN_RULES} --deselect {RULES}::test_rules", False),
        (
            RULES,
            RUN_RULES,
            f"python3 -m pytest -q --ignore {RULES} tests/ && {RUN_RULES}",
            False,
        ),
        # A whole run keeps every file that no left-out value covers.
        (RULES, RUN_RULES, f"{TIER_C} --ignore=tests/slow", False),
        (RULES, RUN_RULES, f"{TIER_C} --deselect=tests/test_other.py::test_x", False),
        (RULES, RUN_RULES, f"{TIER_C} --deselect {RULES}::test_rules", False),
        (RULES, RUN_RULES, "npx vitest run --exclude 'e2e/**'", False),
        (RULES, RUN_RULES, "cargo nextest run --workspace --exclude other", False),
        (
            "web/e2e/login.spec.ts",
            f"{PLAYWRIGHT} web/e2e/login.spec.ts",
            "npx vitest run --root web --exclude 'e2e/**'",
            True,
        ),
        # A file without tests gets no warning.
        ("tests/conftest.py", "python3 -m pytest -q tests/", other, False),
        ("tests/fixtures/a.json", "python3 -m pytest -q tests/", other, False),
        ("tests/data/report.xml", "python3 -m pytest -q tests/", other, False),
    )
    assert [row for row in table if warned(*row[:3]) is not row[3]] == []


def test_gmt_ec_09_brackets_inside_a_parameter_do_not_make_a_duplicate(
    tmp_path: Path,
) -> None:
    """[GMT-EC-09] [Tier C - Integration] brackets inside a parameter do not make a duplicate."""
    reports = vint_support.load_script_module("result_reports")
    parametrized = [f"test_demo_hp_01[{value}]" for value in ("a[b", "a]b", "plain")]
    expected = {
        **dict.fromkeys(parametrized, "test_demo_hp_01"),
        "handles x [DEMO-HP-01]": "handles x [DEMO-HP-01]",
        "test handles x [DEMO-HP-01]": "test handles x [DEMO-HP-01]",
        "test_y::case_1_a": "test_y",
    }
    assert {name: reports.normalize_case_name(name) for name in expected} == expected

    scenarios = tmp_path / "bdd_scenarios.md"
    scenarios.write_text(ds.bdd_text(), encoding="utf-8")
    (tmp_path / "tests").mkdir()
    cases = "".join(
        f'<testcase classname="tests.test_rules" name="{name}"/>'
        for name in parametrized
    )
    report = tmp_path / "report.xml"
    report.write_text(f"<testsuite>{cases}</testsuite>", encoding="utf-8")

    checked = vint_support.run_script(
        "check_bdd_traceability.py",
        "tests",
        "--scenarios",
        str(scenarios),
        "--roots",
        "tests",
        "--ids",
        "DEMO-HP-01",
        "--results",
        str(report),
        cwd=tmp_path,
    )

    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert "Result: 1/1 covered — PASS" in checked.stdout


BROWSER = "import { test } from '@playwright/test';\n"
PLAIN = "export const value = 1;\n"
MENTION = (
    "// This suite needs no '@playwright/test' and no import from '@playwright/test'.\n"
    "const tool = '@playwright/test';\n"
    "const sample = `import { test } from '@playwright/test';`;\n"
    "/* require('@playwright/test') */\n"
)


def test_gmt_ec_10_commands_decide_first_whether_a_planned_test_is_a_browser_test(
    tmp_path: Path,
) -> None:
    """[GMT-EC-10] [Tier C - Integration] commands decide first whether a planned test is a browser test."""
    contract = vint_support.load_script_module("check_task_contract")
    task_contract = vint_support.load_script_module("task_contract")
    repo = vint_support.make_repo(
        tmp_path,
        {
            "b/browser.test.mjs": BROWSER,
            "c/mention.spec.ts": MENTION,
            "d/real.spec.ts": BROWSER,
            "e/one.spec.ts": BROWSER,
            "e/two.spec.ts": PLAIN,
            "e/three.spec.ts": PLAIN,
            "f/one.spec.ts": BROWSER,
            "f/two.spec.ts": BROWSER,
            "f/three.spec.ts": PLAIN,
            "g/one.spec.ts": BROWSER,
            "g/two.spec.ts": PLAIN,
        },
    )

    def asked(files: Sequence[str], rows: Sequence[tuple[str, str]]) -> list[str]:
        bullets = "".join(f"- `{path}`\n" for path in files)
        entries = task_contract.parse_allowed_files(
            f"## Files\n\nAllowed files:\n{bullets}"
        )
        assert len(entries) == len(files)
        check = contract.Checker(repo)
        contract.check_playwright_repeats(
            check,
            ALPHA,
            entries,
            [SimpleNamespace(phase=phase, command=command) for phase, command in rows],
        )
        return re.findall(r"(\S+) is a Playwright spec", "\n".join(check.problems))

    six = [
        "a/new.spec.ts",
        "b/unit.test.mjs",
        "c/mention.spec.ts",
        "d/real.spec.ts",
        "e/fresh.spec.ts",
        "f/fresh.spec.ts",
    ]
    rows = [
        ("GREEN", f"{PLAYWRIGHT} a/new.spec.ts"),
        ("GREEN", "node --test b/unit.test.mjs"),
    ]
    assert asked(six, rows) == ["a/new.spec.ts", "d/real.spec.ts", "f/fresh.spec.ts"]

    fresh = "f/fresh.spec.ts"
    other_runners = (
        ("RED", f"npx --no-install vitest run {fresh}"),
        ("GREEN", f"npx jest@29 {fresh}"),
        ("REGRESSION", "pnpm mocha f"),
        ("TIER-C", f"npm exec -- ava {fresh}"),
        ("GREEN", f"./node_modules/.bin/tap {fresh}"),
        ("GREEN", "yarn uvu f fresh.spec"),
        ("GREEN", f"node --import tsx --test {fresh}"),
        ("GREEN", "node --import tsx --test f"),
        ("GREEN", f"node --test-reporter spec --test {fresh}"),
        ("GREEN", f"./kit/run_safe_node_test.py {fresh}"),
        ("GREEN", f"env CI=1 python3 kit/run_safe_node_test.py {fresh}"),
        ("GREEN", f"bun test {fresh}"),
        ("GREEN", f"deno test --allow-read {fresh}"),
    )
    for row in other_runners:
        assert asked([fresh], [row]) == [], row
    assert asked(["d/real.spec.ts"], [("GREEN", "vitest run d")]) == []
    # Neither a lint row nor a runner that runs another file says anything about the file.
    for row in (
        ("TIER-B", f"eslint {fresh}"),
        ("GREEN", "node --test b/unit.test.mjs"),
    ):
        assert asked([fresh], [row]) == [fresh], row

    cases = {
        # Half of the files beside it is not more than half.
        ("g/fresh.spec.ts", "true"): False,
        # A row runs it with a program that is no known test runner.
        (fresh, f"npm run e2e -- {fresh}"): False,
        # `test` and `exec` of a package manager are no commands of the shell.
        (fresh, f"pnpm test {fresh}"): False,
        (fresh, f"yarn test {fresh}"): False,
        (fresh, f"yarn exec vitest run {fresh}"): False,
        (fresh, f"exec npx vitest run {fresh}"): False,
        # A command that only reads or prints the name of a file does not run it.
        (fresh, f"test -f {fresh}"): True,
        (fresh, f"env CI=1 echo {fresh}"): True,
        (fresh, "cd f && ls"): True,
        # The same file name in another folder is another file.
        ("d/real.spec.ts", "npx vitest run src/real.spec.ts"): True,
        (fresh, "npx vitest run src/fresh.spec.ts"): True,
    }
    wrong = [
        (file, command)
        for (file, command), asks in cases.items()
        if bool(asked([file], [("GREEN", command)])) is not asks
    ]
    assert wrong == []


def test_gmt_st_04_a_file_that_the_epic_itself_created_does_not_make_a_ready_epic_unready(
    tmp_path: Path,
) -> None:
    """[GMT-ST-04] [Tier C - Integration] a file that the epic itself created does not make a ready epic unready."""
    long_file = "".join(f"VALUE_{n} = {n}\n" for n in range(300))

    def big_task(stem: str, allowed: str, blocked_by: Sequence[str] = ()) -> str:
        return with_rows(
            ds.task_text(stem, allowed=(allowed,), blocked_by=blocked_by),
            f"python3 tool.py red{ds.STEMS.index(stem) + 1}",
            "python3 -m pytest -q tests/test_calc.py",
            ("ruff check src/big.py src/old.py", "mypy src/big.py src/old.py"),
        )

    tasks = ds.default_tasks()
    tasks[ALPHA] = big_task(ALPHA, "src/big.py (new)")
    tasks[BETA] = big_task(BETA, "src/big.py", (ALPHA,))
    repo = ds.make_design_repo(
        tmp_path, tasks=tasks, base_files={"src/old.py": long_file}
    )
    planned = design_check(repo)
    assert planned.returncode == 0, planned.stdout + planned.stderr

    done: dict[str, str | None] = {"src/big.py": long_file}
    for folder in (ds.EPIC_PATH, ds.FEATURES_PATH):
        name = f"{folder}/{ALPHA}.md"
        done[name] = as_done((repo / name).read_text(encoding="utf-8"))
    vint_support.commit(repo, "[DEMO] Do the first task", done)
    after = design_check(repo, "--allow-existing-done-new")
    assert after.returncode == 0, after.stdout + after.stderr

    named: dict[str, str | None] = {}
    for folder in (ds.EPIC_PATH, ds.FEATURES_PATH):
        name = f"{folder}/{BETA}.md"
        text = (repo / name).read_text(encoding="utf-8")
        assert "- `src/big.py`\n" in text
        named[name] = text.replace(
            "- `src/big.py`\n", "- `src/big.py`\n- `src/old.py`\n"
        )
    vint_support.commit(repo, "[DEMO] Name an old file", named)

    old = design_check(repo, "--allow-existing-done-new")

    assert old.returncode == 1, old.stdout + old.stderr
    anchors = [line for line in old.stdout.splitlines() if "anchor" in line]
    assert len(anchors) == 1 and anchors[0].startswith(f"{BETA}:Files: src/old.py ")
    assert "Result: 1 problems — FAIL" in old.stdout, old.stdout


def test_gmt_fr_05_a_real_browser_test_without_a_repeated_run_still_fails(
    tmp_path: Path,
) -> None:
    """[GMT-FR-05] [Tier C - Integration] a real browser test without a repeated run still fails."""
    spec = "e2e/login.spec.ts"
    base_files = {
        spec: (
            "// The login flow isn't mocked: see /e2e/*.\n"
            "import { test } from './helpers/fixtures';\n\n"
            "test('logs in', async ({ page }) => { await page.goto('/login'); });\n"
        ),
        "e2e/helpers/fixtures.ts": (
            "// Don't import '@playwright/test' in a spec.\n"
            "export { test } from '@playwright/test';\n"
        ),
    }

    def checked(
        root: Path, files: Mapping[str, str], planned: str, marker: str, command: str
    ) -> subprocess.CompletedProcess[str]:
        """The design check of a task that plans `planned` and runs `command` once."""
        task = ds.task_text(ALPHA, allowed=(planned,), mention="Carries LCD-1.")
        task = task.replace(f"- `{planned}`\n", f"- `{planned}` {marker}\n")
        assert f"- `{planned}` {marker}" in task
        rows = with_rows(task, command, command, (f"eslint {planned}", "tsc --noEmit"))
        return design_check(rules_repo(root, rows, files))

    repeats = "is a Playwright spec that no GREEN or TIER-C row repeats"
    amend = "(amend) — retries the login flow"
    commands = {
        # A filter names the file.
        f"{PLAYWRIGHT} {spec}": True,
        # No filter names it: the import through the helper decides.
        PLAYWRIGHT: True,
        # A command that only names a runner, or its option, does not start one.
        f"echo run_safe_node_test.py {spec} && {PLAYWRIGHT}": True,
        f"python3 tools/show.py run_safe_node_test.py {spec} && {PLAYWRIGHT}": True,
        f"node tools/show.mjs --test {spec} && {PLAYWRIGHT}": True,
        f"node tools/show.mjs --test {spec} --test-only && {PLAYWRIGHT}": True,
        f"{PLAYWRIGHT} {spec} --repeat-each=3": False,
    }
    for number, (command, asks) in enumerate(commands.items()):
        done = checked(tmp_path / f"case{number}", base_files, spec, amend, command)

        assert (f"{spec} {repeats}" in done.stdout) is asks, done.stdout + done.stderr
        if asks:
            assert done.returncode == 1, done.stdout
            assert "add --repeat-each=3" in done.stdout

    # Comments and line ends may stand inside an import.
    helper = "e2e/helpers/fixtures.ts"
    commented = (
        {spec: 'import { test } from /* fixture */ "@playwright/test";\n'},
        {spec: "import { test } from // the runner\n  '@playwright/test';\n"},
        {spec: "const { test } = require /* a */ ( /* b * c */ '@playwright/test');\n"},
        {spec: "import { test } from /* shared */ './helpers/fixtures';\n"},
        {helper: "export { test } from /* it's */ '@playwright/test';\n"},
    )
    for number, changed in enumerate(commented):
        files = {**base_files, **changed}
        done = checked(tmp_path / f"comment{number}", files, spec, amend, PLAYWRIGHT)

        assert f"{spec} {repeats}" in done.stdout, changed

    # The value of a folder option or of an option that leaves files out is no target.
    web = {
        "e2e/login.spec.ts": BROWSER,
        "web/e2e/login.spec.ts": BROWSER,
        "web/e2e/other.spec.ts": BROWSER,
        "web/tests/unit/a.test.mjs": PLAIN,
        "scripts/run_safe_node_test.py": "# Runs node --test.\n",
        "scripts/run_web_e2e.py": "# Takes --test-cmd.\n",
    }
    safe = (
        "python3 scripts/run_safe_node_test.py --cwd web -- web/tests/unit/a.test.mjs"
    )
    vitest = "npx vitest run --root web tests/unit"
    wrapper = "python3 scripts/run_web_e2e.py --cwd web --test-cmd"
    unit = "web/tests/unit/a.test.mjs"
    jest = tuple(
        ("web/e2e/login.spec.ts", amend, f"npx jest {option} {unit} && {PLAYWRIGHT}")
        for option in (
            "--rootDir web",
            "--rootDir=web",
            "--projects web",
            "--roots web",
        )
    )
    still_asked = (
        *jest,
        ("web/e2e/login.spec.ts", amend, f"{safe} && {PLAYWRIGHT}"),
        ("web/e2e/login.spec.ts", amend, f"{vitest} && {PLAYWRIGHT}"),
        ("web/e2e/new.spec.ts", "(new)", f"{wrapper} {PLAYWRIGHT}"),
        (spec, amend, f"npx vitest run --exclude 'e2e/**' && {PLAYWRIGHT}"),
        (spec, amend, f"npx vitest run --exclude={spec} && {PLAYWRIGHT}"),
        (spec, amend, f"npx jest --testPathIgnorePatterns e2e/ src/ && {PLAYWRIGHT}"),
        (
            spec,
            amend,
            f"npx jest --testPathIgnorePatterns login.spec src/ && {PLAYWRIGHT}",
        ),
    )
    silent = []
    for number, (planned, marker, command) in enumerate(still_asked):
        done = checked(tmp_path / f"web{number}", web, planned, marker, command)
        if done.returncode != 1 or f"{planned} {repeats}" not in done.stdout:
            silent.append(command)
    assert silent == []
