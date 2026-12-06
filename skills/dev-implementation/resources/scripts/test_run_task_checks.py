#!/usr/bin/env python3
"""Tests for task_contract.py and run_task_checks.py.

Run: python3 -m unittest skills/dev-implementation/resources/scripts/test_run_task_checks.py
"""
from __future__ import annotations
import contextlib
import importlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
tc: Any = importlib.import_module("task_contract")

from run_task_checks import main

TABLE_HEAD = "| ID | Phase | Command | Expect | Needs |\n|----|-------|---------|--------|-------|\n"
EPIC = ".devtool/epic/demo"
TASK = f"{EPIC}/task_1_demo.md"
EVIDENCE = f"{EPIC}/evidence/task_1_demo.json"
TICKS = "`" * 3


def task_text(rows: str, allowed: str = "- `feature.txt` (new)", after_table: str = "",
              head: str = TABLE_HEAD, evidence: str = "") -> str:
    ev_part = f"\nEvidence files:\n{evidence}\n" if evidence else ""
    return (f"# Task 1\n\n## Files\n\nAllowed files:\n{allowed}\n{ev_part}\nRead-only context:\n- `x` - note\n\n"
            f"## Verification\n\n{head}{rows}\n{after_table}\n## Definition of Done\n\n- done (V1)\n")


def hld_text(protected: str = "") -> str:
    line = f"Protected paths: {protected}\n" if protected else ""
    return f"# Epic\n\n## Integration Test Plan\n\n{line}Integration test roots: tests\n"


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                          check=True).stdout


class RepoCase(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "demo@example.com")
        git(self.root, "config", "user.name", "Demo")

    def write(self, relative: str, text: str) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def commit(self) -> None:
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")

    def epic(self, rows: str, protected: str = "", **kwargs: Any) -> Path:
        self.write(f"{EPIC}/demo.en.md", hld_text(protected))
        self.write(f"{EPIC}/bdd_scenarios.en.md", "# Scenarios\n")
        task = self.write(TASK, task_text(rows, **kwargs))
        self.commit()
        return task

    def run_cli(self, *argv: str | Path) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = main([str(arg) for arg in argv])
            except SystemExit as exit_:
                code = int(exit_.code) if exit_.code is not None else 0
        return code, out.getvalue(), err.getvalue()

    def evidence(self) -> dict[str, Any]:
        return json.loads((self.root / EVIDENCE).read_text(encoding="utf-8"))  # type: ignore[no-any-return]

    def run_rows(self) -> dict[str, Any]:
        return {row["id"]: row for row in self.evidence()["runs"]["verify"]["rows"]}


class ParserTest(unittest.TestCase):
    def test_section_stops_at_next_heading_and_ignores_fenced_headings(self) -> None:
        text = f"# T\n\n## A\n\none\n{TICKS}\n## not a heading\n{TICKS}\n\n## B\n\ntwo\n"
        sec_a = tc.section(text, "A")
        assert sec_a is not None
        self.assertIn("one", sec_a)
        self.assertIn("not a heading", sec_a)
        self.assertNotIn("two", sec_a)
        self.assertIsNone(tc.section(text, "Missing"))

    def test_parse_expect_accepts_the_grammar(self) -> None:
        expect = tc.parse_expect('exit 0; contains "passed"; contains "ok"; results build/a.xml')
        self.assertEqual(expect, tc.Expect(0, False, ("passed", "ok"), "build/a.xml"))
        self.assertEqual(tc.parse_expect("exit non-zero"), tc.Expect(None, True, (), None))

    def test_parse_expect_rejects_everything_else(self) -> None:
        for bad in ("", "exit", "exit 0;contains \"x\"", "contains \"x\"", "exit 0; results a; results b",
                    "exit 0; contains x", "exit 0; unknown", 'exit 0; contains "a"b"'):
            with self.subTest(bad=bad), self.assertRaises(tc.ContractError):
                tc.parse_expect(bad)

    def test_parse_verification_rows_and_red_na(self) -> None:
        rows = ("| V1 | RED | `a \\| b` | exit non-zero | — |\n"
                "| V2 | TIER-C | `echo hi` | exit 0; results out.xml | DEMO_ONE, DEMO_TWO |\n")
        parsed, reason = tc.parse_verification(task_text(rows, after_table="RED: n/a - nothing new\n"))
        self.assertEqual([row.id for row in parsed], ["V1", "V2"])
        self.assertEqual(parsed[0].command, "a | b")
        self.assertEqual(parsed[1].needs, ("DEMO_ONE", "DEMO_TWO"))
        self.assertEqual(parsed[0].needs, ())
        self.assertEqual(parsed[1].expect.results, "out.xml")
        self.assertEqual(parsed[1].expect_text, "exit 0; results out.xml")
        self.assertEqual(reason, "nothing new")
        self.assertIsNone(tc.parse_verification(task_text(rows))[1])

    def test_parse_verification_rejects_malformed_tables(self) -> None:
        good = "| V1 | GREEN | `true` | exit 0 | — |\n"
        cases = {
            "missing section": "# T\n",
            "no expect column": task_text("| V1 | GREEN | `true` | — |\n",
                                          head="| ID | Phase | Command | Needs |\n|--|--|--|--|\n"),
            "duplicate id": task_text(good + good),
            "bad phase": task_text("| V1 | BLUE | `true` | exit 0 | — |\n"),
            "two code spans": task_text("| V1 | GREEN | `a` `b` | exit 0 | — |\n"),
            "no code span": task_text("| V1 | GREEN | true | exit 0 | — |\n"),
            "bad needs": task_text("| V1 | GREEN | `true` | exit 0 | lower |\n"),
            "bad expect": task_text("| V1 | GREEN | `true` | passes | — |\n"),
        }
        for name, text in cases.items():
            with self.subTest(name), self.assertRaises(tc.ContractError):
                tc.parse_verification(text)

    def test_contract_error_names_the_row(self) -> None:
        with self.assertRaisesRegex(tc.ContractError, "V7"):
            tc.parse_verification(task_text("| V7 | BLUE | `true` | exit 0 | — |\n"))

    def test_parse_allowed_files_and_protected_paths(self) -> None:
        text = task_text("", allowed="- `a/b.py` (new)\n- `c/**`")
        self.assertEqual(tc.parse_allowed_files(text),
                         [tc.AllowedPath("a/b.py", True), tc.AllowedPath("c/**", False)])
        self.assertEqual(tc.parse_protected_paths(hld_text(".agents/**, x/y.md")), [".agents/**", "x/y.md"])
        self.assertEqual(tc.parse_protected_paths(hld_text()), [])

    def test_path_matches(self) -> None:
        self.assertTrue(tc.path_matches("scripts/**", "scripts/a/b.py"))
        self.assertTrue(tc.path_matches("scripts/*.py", "scripts/a.py"))
        self.assertFalse(tc.path_matches("scripts/*.py", "scripts/a/b.py"))
        self.assertTrue(tc.path_matches("a?.py", "ab.py"))
        self.assertFalse(tc.path_matches("a?.py", "a/.py"))
        self.assertTrue(tc.path_matches("a.py", "a.py"))
        self.assertFalse(tc.path_matches("a.py", "ab.py"))
        self.assertTrue(tc.path_matches("a/**/b.py", "a/b.py"))
        self.assertTrue(tc.path_matches("a/**/b.py", "a/x/y/b.py"))
        self.assertFalse(tc.path_matches("a.b", "aXb"))


class GitHelpersTest(RepoCase):
    def test_program_of_unwraps_and_requires_a_tracked_file(self) -> None:
        self.write("tools/check.py", "")
        self.write("run.sh", "")
        self.commit()
        cases = {
            "python3 tools/check.py --x": "tools/check.py",
            "uv run python3 tools/check.py": "tools/check.py",
            "env A=1 B=2 bash ./run.sh && echo hi": "run.sh",
            "./run.sh | cat": "run.sh",
            "python3 -m unittest tools/check.py": None,
            "python3 -c 'print(1)'": None,
            "python3 -u tools/check.py": "tools/check.py",
            "python3 missing.py": None,
            "echo hi": None,
            "": None,
        }
        for command, expected in cases.items():
            with self.subTest(command=command):
                self.assertEqual(tc.program_of(command, self.root), expected)

    def test_epic_layout(self) -> None:
        task = self.epic("| V1 | GREEN | `true` | exit 0 | — |\n")
        layout = tc.epic_layout(task)
        self.assertEqual(layout.root, self.root)
        self.assertEqual(layout.epic_dir, self.root / EPIC)
        self.assertEqual(layout.hld, self.root / EPIC / "demo.en.md")
        self.assertEqual(layout.scenarios, self.root / EPIC / "bdd_scenarios.en.md")
        self.assertEqual(layout.evidence, self.root / EVIDENCE)
        features = self.write(".devtool/features/task_1_demo.md", "x")
        with self.assertRaisesRegex(tc.ContractError, "pass the task's mirror under"):
            tc.epic_layout(features)

    def test_fingerprint_sees_untracked_files_and_leaves_the_index_alone(self) -> None:
        self.write("a.txt", "one\n")
        self.commit()
        tree_clean, patch_clean = tc.fingerprint(self.root)
        self.assertIsNone(patch_clean)
        self.write("b.txt", "two\n")
        self.write(f"{EPIC}/ignored.md", "no effect")
        tree_dirty, patch_dirty = tc.fingerprint(self.root)
        self.assertNotEqual(tree_clean, tree_dirty)
        self.assertTrue(patch_dirty)
        self.assertEqual(git(self.root, "status", "--porcelain").count("??"), 2)
        self.assertEqual(git(self.root, "diff", "--cached", "--name-only"), "")

    def test_fingerprint_ignores_devtool_in_the_worktree_and_in_head(self) -> None:
        self.write("a.txt", "one\n")
        self.write(f"{EPIC}/task_1_demo.md", "first\n")
        self.commit()
        clean = tc.fingerprint(self.root)
        self.write(f"{EPIC}/task_1_demo.md", "second\n")
        self.write(".devtool/features/task_1_demo.md", "new\n")
        self.assertEqual(tc.fingerprint(self.root), clean)
        self.commit()  # a new HEAD whose only difference is under .devtool/
        self.assertEqual(tc.fingerprint(self.root), clean)

    def test_changed_paths_includes_both_sides_of_a_rename(self) -> None:
        self.write("old.txt", "x\n")
        self.write("keep.txt", "y\n")
        self.commit()
        git(self.root, "mv", "old.txt", "new.txt")
        self.write("untracked/deep.txt", "z")
        self.assertEqual(sorted(tc.changed_paths(self.root)),
                         ["new.txt", "old.txt", "untracked/deep.txt"])

    def test_evidence_round_trip(self) -> None:
        path = self.root / "a" / "b.json"
        self.assertIsNone(tc.load_evidence(path))
        tc.save_evidence(path, {"k": [1]})
        self.assertEqual(path.read_text(encoding="utf-8"), '{\n  "k": [\n    1\n  ]\n}\n')
        self.assertEqual(tc.load_evidence(path), {"k": [1]})


class RecorderTest(RepoCase):
    def test_vth_hp_02_red_then_verify_records_passing_evidence(self) -> None:
        rows = ("| V1 | RED | `test -f feature.txt` | exit non-zero | — |\n"
                "| V2 | GREEN | `test -f feature.txt && echo found` | exit 0; contains \"found\" | — |\n")
        task = self.epic(rows)
        code, out, _ = self.run_cli("red", task)
        self.assertEqual(code, 0, out)
        self.write("feature.txt", "hello\n")
        code, out, _ = self.run_cli("verify", task)
        self.assertEqual(code, 0, out)
        self.assertIn("Result: PASS", out)
        evidence = self.evidence()
        self.assertEqual(evidence["schema"], 1)
        self.assertEqual(evidence["task"], "task_1_demo")
        for kind in ("red", "verify"):
            run = evidence["runs"][kind]
            self.assertEqual(run["head"], git(self.root, "rev-parse", "HEAD").strip())
            self.assertTrue(run["tree"] and run["started"] and run["finished"])
        self.assertIsNone(evidence["runs"]["red"]["patch_id"])
        self.assertTrue(evidence["runs"]["verify"]["patch_id"])
        red_row = evidence["runs"]["red"]["rows"][0]
        self.assertEqual((red_row["outcome"], red_row["exit"]), ("PASS", 1))
        verify_rows = evidence["runs"]["verify"]["rows"]
        self.assertEqual([row["id"] for row in verify_rows], ["V2", "SCOPE"])
        self.assertEqual(verify_rows[0]["outcome"], "PASS")
        self.assertEqual(verify_rows[0]["output_tail"], ["found"])
        self.assertEqual(len(verify_rows[0]["output_sha256"]), 64)
        self.assertEqual(verify_rows[0]["expect"], 'exit 0; contains "found"')
        self.assertEqual((verify_rows[1]["phase"], verify_rows[1]["outcome"]), ("SCOPE", "PASS"))
        self.assertEqual(verify_rows[1]["changed"], ["feature.txt"])

    def test_vth_ec_05_unset_needs_variable_blocks_without_running(self) -> None:
        task = self.epic("| V1 | TIER-C | `touch ran.txt` | exit 0 | DEMO_DATABASE_URL |\n")
        env = {key: value for key, value in os.environ.items() if key != "DEMO_DATABASE_URL"}
        with mock.patch.dict(os.environ, env, clear=True):
            code, out, _ = self.run_cli("verify", task)
        self.assertEqual(code, 1)
        row = self.run_rows()["V1"]
        self.assertEqual((row["outcome"], row["reason"], row["exit"]), ("BLOCKED", "unset: DEMO_DATABASE_URL", None))
        self.assertFalse((self.root / "ran.txt").exists())
        self.assertIn("Result: FAIL", out)

    def test_empty_needs_variable_is_blocked_and_set_one_runs(self) -> None:
        task = self.epic("| V1 | GREEN | `true` | exit 0 | DEMO_FLAG |\n", allowed="- `x` (new)")
        with mock.patch.dict(os.environ, {"DEMO_FLAG": ""}):
            self.assertEqual(self.run_cli("verify", task)[0], 1)
        self.assertEqual(self.run_rows()["V1"]["outcome"], "BLOCKED")
        with mock.patch.dict(os.environ, {"DEMO_FLAG": "1"}):
            self.assertEqual(self.run_cli("verify", task)[0], 0)

    def test_vth_st_02_scope_rejects_outside_and_protected_changes(self) -> None:
        self.write("scripts/verify_coverage.py", "print('ok')\n")
        task = self.epic("| V1 | GREEN | `python3 scripts/verify_coverage.py` | exit 0 | — |\n",
                         allowed="- `scripts/**`")
        self.write("outside.txt", "stray\n")
        self.write("scripts/verify_coverage.py", "print('weakened')\n")
        code, out, _ = self.run_cli("verify", task)
        self.assertEqual(code, 1)
        scope = self.run_rows()["SCOPE"]
        self.assertEqual(scope["outcome"], "FAIL")
        self.assertIn("outside Allowed files: outside.txt", scope["violations"])
        self.assertIn("protected path not named exactly in Allowed files: scripts/verify_coverage.py",
                      scope["violations"])
        self.assertIn("outside.txt", out)

    def test_deleting_a_protected_program_fails_scope(self) -> None:
        self.write("scripts/verify_coverage.py", "print('ok')\n")
        task = self.epic("| V1 | GREEN | `true` | exit 0 | — |\n| V2 | GREEN | `python3 scripts/verify_coverage.py` | exit 0 | — |\n",
                         allowed="- `scripts/**`")
        (self.root / "scripts/verify_coverage.py").unlink()
        self.assertEqual(self.run_cli("verify", task)[0], 1)
        self.assertIn("protected path not named exactly in Allowed files: scripts/verify_coverage.py",
                      self.run_rows()["SCOPE"]["violations"])

    def test_exact_allowed_entry_authorises_a_protected_program(self) -> None:
        self.write("scripts/verify_coverage.py", "print('ok')\n")
        task = self.epic("| V1 | GREEN | `python3 scripts/verify_coverage.py` | exit 0 | — |\n",
                         allowed="- `scripts/verify_coverage.py`")
        self.write("scripts/verify_coverage.py", "print('changed')\n")
        self.assertEqual(self.run_cli("verify", task)[0], 0)

    def test_hld_protected_paths_count_even_under_devtool(self) -> None:
        task = self.epic("| V1 | GREEN | `true` | exit 0 | — |\n",
                         protected=f"{EPIC}/bdd_scenarios.en.md", allowed="- `x` (new)")
        self.write(f"{EPIC}/bdd_scenarios.en.md", "# edited\n")
        self.write(f"{EPIC}/notes.md", "ignored under .devtool\n")
        self.assertEqual(self.run_cli("verify", task)[0], 1)
        violations = self.run_rows()["SCOPE"]["violations"]
        self.assertEqual(violations, [f"protected path not named exactly in Allowed files: {EPIC}/bdd_scenarios.en.md"])

    def test_program_of_a_sibling_task_row_is_protected(self) -> None:
        self.write("tools/grade.py", "print(1)\n")
        task = self.epic("| V1 | GREEN | `true` | exit 0 | — |\n", allowed="- `tools/**`")
        self.write(f"{EPIC}/task_2_other.md", task_text("| V1 | GREEN | `python3 tools/grade.py` | exit 0 | — |\n"))
        self.commit()
        self.write("tools/grade.py", "print(2)\n")
        self.assertEqual(self.run_cli("verify", task)[0], 1)
        self.assertIn("protected path not named exactly in Allowed files: tools/grade.py",
                      self.run_rows()["SCOPE"]["violations"])

    def test_vth_fr_01_slow_row_and_stale_report_fail_closed(self) -> None:
        self.write("report.xml", "<testsuites/>")
        os.utime(self.root / "report.xml", (1_000_000, 1_000_000))
        rows = ("| V1 | GREEN | `sleep 20` | exit 0 | — |\n"
                "| V2 | TIER-C | `true` | exit 0; results report.xml | — |\n")
        task = self.epic(rows, allowed="- `x` (new)")
        code, _, _ = self.run_cli("verify", task, "--timeout", "1")
        self.assertEqual(code, 1)
        by_id = self.run_rows()
        self.assertEqual((by_id["V1"]["outcome"], by_id["V1"]["reason"]), ("FAIL", "timeout after 1 s"))
        self.assertEqual((by_id["V2"]["outcome"], by_id["V2"]["reason"]),
                         ("FAIL", "results not produced by this run"))
        self.assertEqual(by_id["V2"]["results"], {"path": "report.xml", "fresh": False})

    def test_fresh_results_file_and_directory_pass(self) -> None:
        rows = ("| V1 | TIER-C | `mkdir -p out && echo '<x/>' > out/a.xml` | exit 0; results out | — |\n"
                "| V2 | TIER-C | `echo '{}' > single.json` | exit 0; results single.json | — |\n")
        task = self.epic(rows, allowed="- `out/**` (new)\n- `single.json` (new)")
        self.assertEqual(self.run_cli("verify", task)[0], 0)
        by_id = self.run_rows()
        empty = {"totals": {"passed": 0, "failed": 0, "skipped": 0}, "cases": []}
        self.assertEqual(by_id["V1"]["results"], {"path": "out", "fresh": True, "digest": empty})
        self.assertEqual(by_id["V2"]["results"], {"path": "single.json", "fresh": True, "digest": empty})

    def test_results_digest_covers_scenario_identifiers_and_bad_reports_fail(self) -> None:
        report = ("<testsuite><testcase classname='a' name='test_demo_hp_01_x'/>"
                  "<testcase name='other'/></testsuite>")
        rows = (f"| V1 | TIER-C | `mkdir -p out && echo \"{report}\" > out/a.xml` | exit 0; results out | — |\n"
                "| V2 | TIER-C | `echo plain > bad.xml` | exit 0; results bad.xml | — |\n")
        task = self.epic(rows, allowed="- `out/**` (new)\n- `bad.xml` (new)")
        self.write(f"{EPIC}/bdd_scenarios.en.md", f"{TICKS}gherkin\nScenario: [DEMO-HP-01] One\n{TICKS}\n")
        self.assertEqual(self.run_cli("verify", task)[0], 1)
        by_id = self.run_rows()
        self.assertEqual(by_id["V1"]["results"]["digest"], {
            "totals": {"passed": 1, "failed": 0, "skipped": 0},
            "cases": [{"name": "test_demo_hp_01_x", "classname": "a", "status": "passed"}]})
        self.assertEqual((by_id["V2"]["outcome"], by_id["V2"]["reason"]),
                         ("FAIL", "results in neither format"))

    def test_an_old_report_beside_a_fresh_one_proves_nothing(self) -> None:
        self.write("out/old.xml", "<testsuite><testcase name='test_demo_hp_01_old'/></testsuite>")
        self.write("stale/old.xml", "<testsuite><testcase name='test_demo_hp_01_old'/></testsuite>")
        for old in ("out/old.xml", "stale/old.xml"):
            os.utime(self.root / old, (1_000_000, 1_000_000))
        rows = ("| V1 | TIER-C | `echo \"<testsuite><testcase name='other'/></testsuite>\" > out/new.xml` "
                "| exit 0; results out | — |\n"
                "| V2 | TIER-C | `true` | exit 0; results stale | — |\n")
        task = self.epic(rows, allowed="- `out/**`")
        self.write(f"{EPIC}/bdd_scenarios.en.md", f"{TICKS}gherkin\nScenario: [DEMO-HP-01] One\n{TICKS}\n")
        self.assertEqual(self.run_cli("verify", task)[0], 1)
        by_id = self.run_rows()
        self.assertEqual(by_id["V1"]["outcome"], "PASS")
        self.assertEqual(by_id["V1"]["results"]["digest"]["cases"], [])
        self.assertEqual((by_id["V2"]["outcome"], by_id["V2"]["reason"]), ("FAIL", "results not produced by this run"))

    def test_scope_reads_hld_protection_from_head(self) -> None:
        self.write("scripts/verify.sh", "echo ok\n")
        task = self.epic("| V1 | GREEN | `true` | exit 0 | — |\n", protected="scripts/verify.sh",
                         allowed="- `scripts/**`")
        self.write(f"{EPIC}/demo.en.md", hld_text())  # the task drops its own protection
        self.write("scripts/verify.sh", "echo weakened\n")
        self.assertEqual(self.run_cli("verify", task)[0], 1)
        self.assertEqual(self.run_rows()["SCOPE"]["violations"],
                         ["protected path not named exactly in Allowed files: scripts/verify.sh"])

    def test_scope_reads_task_rows_from_head_and_new_task_files_from_the_tree(self) -> None:
        self.write("tools/grade.py", "print(1)\n")
        self.write("tools/other.py", "print(1)\n")
        task = self.epic("| V1 | GREEN | `python3 tools/grade.py` | exit 0 | — |\n", allowed="- `tools/**`")
        self.write(TASK, task_text("| V1 | GREEN | `true` | exit 0 | — |\n", allowed="- `tools/**`"))
        self.write(f"{EPIC}/task_2_new.md", task_text("| V1 | GREEN | `python3 tools/other.py` | exit 0 | — |\n"))
        self.write("tools/grade.py", "print(2)\n")
        self.write("tools/other.py", "print(2)\n")
        self.assertEqual(self.run_cli("verify", task)[0], 1)
        self.assertEqual(self.run_rows()["SCOPE"]["violations"],
                         ["protected path not named exactly in Allowed files: tools/grade.py",
                          "protected path not named exactly in Allowed files: tools/other.py"])

    def test_missing_results_path_is_not_fresh(self) -> None:
        task = self.epic("| V1 | TIER-C | `true` | exit 0; results nowhere.xml | — |\n")
        self.assertEqual(self.run_cli("verify", task)[0], 1)
        self.assertEqual(self.run_rows()["V1"]["reason"], "results not produced by this run")

    def test_mismatches_fail_but_every_row_still_runs(self) -> None:
        rows = ("| V1 | GREEN | `echo hello; exit 3` | exit 0 | — |\n"
                "| V2 | GREEN | `echo hello` | exit 0; contains \"absent\" | — |\n"
                "| V3 | GREEN | `echo hello` | exit 0; contains \"hello\" | — |\n")
        task = self.epic(rows, allowed="- `x` (new)")
        self.assertEqual(self.run_cli("verify", task)[0], 1)
        by_id = self.run_rows()
        self.assertEqual([by_id[name]["outcome"] for name in ("V1", "V2", "V3")], ["FAIL", "FAIL", "PASS"])
        self.assertEqual(by_id["V1"]["exit"], 3)
        self.assertIn("3", by_id["V1"]["reason"])
        self.assertIn("absent", by_id["V2"]["reason"])

    def test_stderr_is_combined_and_tail_keeps_the_last_twenty_five_lines(self) -> None:
        rows = ("| V1 | GREEN | `seq 1 100; echo oops >&2` | exit 0; contains \"oops\" | — |\n")
        task = self.epic(rows, allowed="- `x` (new)")
        self.assertEqual(self.run_cli("verify", task)[0], 0)
        tail = self.run_rows()["V1"]["output_tail"]
        self.assertEqual(len(tail), 25)
        self.assertEqual(tail[-1], "oops")

    def test_pipefail_applies(self) -> None:
        task = self.epic("| V1 | GREEN | `false \\| cat` | exit 1 | — |\n", allowed="- `x` (new)")
        self.assertEqual(self.run_cli("verify", task)[0], 0)

    def test_a_run_replaces_the_previous_run_of_its_kind(self) -> None:
        task = self.epic("| V1 | GREEN | `true` | exit 0 | — |\n| V2 | RED | `false` | exit non-zero | — |\n",
                         allowed="- `x` (new)")
        self.run_cli("red", task)
        first = self.evidence()["runs"]["red"]["started"]
        self.run_cli("verify", task)
        self.run_cli("red", task)
        evidence = self.evidence()
        self.assertGreaterEqual(evidence["runs"]["red"]["started"], first)
        self.assertEqual(set(evidence["runs"]), {"red", "verify"})
        self.assertEqual([row["id"] for row in evidence["runs"]["red"]["rows"]], ["V2"])

    def test_red_without_red_rows_or_with_red_na_exits_two(self) -> None:
        task = self.epic("| V1 | GREEN | `true` | exit 0 | — |\n", after_table="RED: n/a — bootstrap\n")
        code, _, err = self.run_cli("red", task)
        self.assertEqual(code, 2)
        self.assertIn("RED", err)
        self.assertFalse((self.root / EVIDENCE).exists())
        self.write(TASK, task_text("| V1 | GREEN | `true` | exit 0 | — |\n"))
        self.assertEqual(self.run_cli("red", task)[0], 2)

    def test_vth_fr_05_unparseable_task_exits_two_and_writes_no_evidence(self) -> None:
        task = self.epic("| V1 | GREEN | `true` | — |\n",
                         head="| ID | Phase | Command | Needs |\n|--|--|--|--|\n")
        code, _, err = self.run_cli("verify", task)
        self.assertEqual(code, 2)
        self.assertIn("Expect", err)
        self.assertFalse((self.root / EVIDENCE).exists())

    def test_mirror_outside_the_epic_directory_exits_two(self) -> None:
        self.epic("| V1 | GREEN | `true` | exit 0 | — |\n")
        outside = self.write("docs/task_1_demo.md", task_text("| V1 | GREEN | `true` | exit 0 | — |\n"))
        code, _, err = self.run_cli("verify", outside)
        self.assertEqual(code, 2)
        self.assertIn("pass the task's mirror under", err)
        outside.unlink()

        orphan_features = self.write(
            ".devtool/features/task_9_orphan.md",
            task_text("| V1 | GREEN | `true` | exit 0 | — |\n"),
        )
        code_orphan, _, err_orphan = self.run_cli("verify", orphan_features)
        self.assertEqual(code_orphan, 2)
        self.assertIn("pass the task's mirror under", err_orphan)

        features = self.write(
            ".devtool/features/task_1_demo.md",
            task_text("| V1 | GREEN | `true` | exit 0 | — |\n"),
        )
        self.write("feature.txt", "ok\n")
        code_ok, out_ok, _ = self.run_cli("verify", features)
        self.assertEqual(code_ok, 0, out_ok)

    def test_usage_errors_exit_two(self) -> None:
        self.assertEqual(self.run_cli("verify")[0], 2)
        self.assertEqual(self.run_cli("verify", self.root / "nope.md")[0], 2)

    def test_status_is_read_only_and_reports_the_gate_verdict(self) -> None:
        task = self.epic("| V1 | GREEN | `true` | exit 0 | — |\n", allowed="- `x` (new)")
        code, out, _ = self.run_cli("status", task)
        self.assertEqual(code, 1)
        self.assertIn("done gate: FAIL", out)
        self.assertIn("condition 1:", out)
        self.assertFalse((self.root / EVIDENCE).exists())
        self.write("x", "change\n")
        self.assertEqual(self.run_cli("verify", task)[0], 0)
        code, out, _ = self.run_cli("status", task)
        self.assertEqual((code, "verify: head" in out, "V1 GREEN PASS" in out), (0, True, True))
        self.assertIn("done gate: PASS", out)
        self.assertEqual(self.run_cli("status")[0], 2)

    def test_TCAE_HP_01_done_gate_enforces_evidence_files(self) -> None:
        """[TCAE-HP-01] Done gate condition 8 requires declared Evidence files to exist and be non-empty."""
        ev_rel = f"{EPIC}/evidence/baseline.txt"
        task = self.epic(
            "| V1 | GREEN | `true` | exit 0 | — |\n",
            allowed="- `feature.txt` (new)",
            evidence=f"- `{ev_rel}` (new)",
        )
        self.write("feature.txt", "code\n")
        self.assertEqual(self.run_cli("verify", task)[0], 0)

        # 1. Baseline file does not exist yet -> status fails condition 8
        code, out, _ = self.run_cli("status", task)
        self.assertEqual(code, 1)
        self.assertIn("done gate: FAIL", out)
        self.assertIn(f"condition 8: evidence file {ev_rel} declared in Evidence files was not created or is empty", out)

        # 2. Baseline file exists but is empty (0 bytes) -> still fails condition 8
        self.write(ev_rel, "")
        code, out, _ = self.run_cli("status", task)
        self.assertEqual(code, 1)
        self.assertIn("done gate: FAIL", out)
        self.assertIn(f"condition 8: evidence file {ev_rel} declared in Evidence files was not created or is empty", out)

        # 3. Baseline file exists and is non-empty -> passes done gate!
        self.write(ev_rel, "evidence content\n")
        code, out, _ = self.run_cli("status", task)
        self.assertEqual(code, 0)
        self.assertIn("done gate: PASS", out)

    def test_regression_phase_and_dod_checkbox_gate(self) -> None:
        """REGRESSION phase executes during verify and unchecked DoD `- [ ]` blocks done gate until ticked `[x]`."""
        rows = (
            "| V1 | GREEN | `true` | exit 0 | — |\n"
            "| V2 | REGRESSION | `echo '42 passed'` | exit 0; contains \"42 passed\" | — |\n"
        )
        raw = task_text(rows, allowed="- `feature.txt` (new)").replace(
            "- done (V1)\n",
            "- [ ] Unit test passes (V1)\n- [ ] Regression suite passes (V2)\n",
        )
        self.write(f"{EPIC}/demo.en.md", hld_text())
        self.write(f"{EPIC}/bdd_scenarios.en.md", "# Scenarios\n")
        task = self.write(TASK, raw)
        self.commit()

        self.write("feature.txt", "ok\n")
        code, out, _ = self.run_cli("verify", task)
        self.assertEqual(code, 0, out)
        self.assertIn("V2 REGRESSION PASS", out)

        # Unchecked `- [ ]` fails done gate condition 9
        st_code, st_out, _ = self.run_cli("status", task)
        self.assertEqual(st_code, 1, st_out)
        self.assertIn("condition 9: Definition of Done contains unchecked '- [ ]' item(s)", st_out)

        # Rewriting a DoD criterion before `(Vn)` is caught as TASK_TAMPERED_ERROR
        tampered = raw.replace(
            "- [ ] Unit test passes (V1)\n- [ ] Regression suite passes (V2)\n",
            "- [x] Unit test passes - returns 200 (V1)\n- [x] Regression suite passes (V2)\n",
        )
        self.write(TASK, tampered)
        t_code, t_out, _ = self.run_cli("status", task)
        self.assertEqual(t_code, 1, t_out)
        self.assertIn("TASK_TAMPERED_ERROR", t_out)

        # Deleting the `- [ ]` checkbox prefix to turn bullets into plain `- ` is also caught as TASK_TAMPERED_ERROR
        deleted_box = raw.replace(
            "- [ ] Unit test passes (V1)\n- [ ] Regression suite passes (V2)\n",
            "- Unit test passes (V1)\n- Regression suite passes (V2)\n",
        )
        self.write(TASK, deleted_box)
        d_code, d_out, _ = self.run_cli("status", task)
        self.assertEqual(d_code, 1, d_out)
        self.assertIn("TASK_TAMPERED_ERROR", d_out)

        # Ticking `- [x]` with post-reference mechanical result notes passes done gate and does not trigger TASK_TAMPERED_ERROR
        ticked = raw.replace(
            "- [ ] Unit test passes (V1)\n- [ ] Regression suite passes (V2)\n",
            "- [x] Unit test passes (V1) — exit 0, 1 passed\n- [x] Regression suite passes (V2) — exit 0, 42 passed\n",
        )
        self.write(TASK, ticked)
        st_code2, st_out2, _ = self.run_cli("status", task)
        self.assertEqual(st_code2, 0, st_out2)
        self.assertIn("done gate: PASS", st_out2)


class PytestRedSemanticsTest(RepoCase):
    REASON = ("Invalid pytest RED phase: must fail on a collected test (exit 1 or 2), "
              "not missing file (exit 4) or zero selected tests (exit 5).")

    def test_mvls_hp_01_collected_pytest_failure_is_valid_red(self) -> None:
        """[MVLS-HP-01] Valid collected pytest failure qualifies as RED PASS."""
        cmd = 'python3 -c \'import sys; sys.stdout.write("FAILED test_a.py::test_x - AssertionError\\n=== 1 failed in 0.05s ===\\n"); sys.exit(1)\''
        runner = self.write("mock_pytest.sh", f"#!/bin/sh\n{cmd}\n")
        runner.chmod(0o755)
        task = self.epic(f"| V1 | RED | `{runner} -m pytest test_a.py` | exit non-zero | — |\n")
        code, out, _ = self.run_cli("red", task)
        self.assertEqual(code, 0)
        self.assertIn("V1 RED PASS", out)
        row = self.evidence()["runs"]["red"]["rows"][0]
        self.assertEqual(row["outcome"], "PASS")
        self.assertIsNone(row["reason"])

    def test_mvls_ec_01_missing_pytest_file_fails_red(self) -> None:
        """[MVLS-EC-01] Pytest exit 4 missing file fails RED with exact reason."""
        cmd = 'python3 -c \'import sys; sys.stderr.write("ERROR: file or directory not found: test_missing.py\\n"); sys.exit(4)\''
        runner = self.write("pytest", f"#!/bin/sh\n{cmd}\n")
        runner.chmod(0o755)
        task = self.epic(f"| V1 | RED | `{runner} test_missing.py` | exit non-zero | — |\n")
        code, out, _ = self.run_cli("red", task)
        self.assertEqual(code, 1)
        self.assertIn("V1 RED FAIL", out)
        self.assertIn(self.REASON, out)
        row = self.evidence()["runs"]["red"]["rows"][0]
        self.assertEqual(row["outcome"], "FAIL")
        self.assertEqual(row["reason"], self.REASON)

    def test_mvls_ec_02_empty_pytest_selection_fails_red(self) -> None:
        """[MVLS-EC-02] Pytest exit 5 zero selected tests fails RED with exact reason."""
        cmd = 'python3 -c \'import sys; sys.stdout.write("collected 5 items / 0 selected\\n=== 5 deselected in 0.01s ===\\n"); sys.exit(5)\''
        runner = self.write("pytest", f"#!/bin/sh\n{cmd}\n")
        runner.chmod(0o755)
        task = self.epic(f"| V1 | RED | `{runner} -k unknown test_a.py` | exit non-zero | — |\n")
        code, _out, _ = self.run_cli("red", task)
        self.assertEqual(code, 1)
        row = self.evidence()["runs"]["red"]["rows"][0]
        self.assertEqual(row["outcome"], "FAIL")
        self.assertEqual(row["reason"], self.REASON)

    def test_mvls_ec_04_token_aware_pytest_classification(self) -> None:
        """[MVLS-EC-04] Distinguish supported wrappers from unrelated text."""
        # Unrelated text containing "pytest" should not be treated as a pytest invocation
        task = self.epic("| V1 | RED | `echo pytest; exit 1` | exit non-zero | — |\n")
        code, out, _ = self.run_cli("red", task)
        self.assertEqual(code, 0)
        self.assertIn("V1 RED PASS", out)
        row = self.evidence()["runs"]["red"]["rows"][0]
        self.assertEqual(row["outcome"], "PASS")

    def test_mvls_st_01_invalid_red_recording_transitions_to_fail(self) -> None:
        """[MVLS-ST-01] Ordinary expect accepts non-zero but invalid pytest transitions to FAIL."""
        cmd = 'python3 -c \'import sys; sys.stdout.write("collected 0 items\\n"); sys.exit(5)\''
        runner = self.write("pytest", f"#!/bin/sh\n{cmd}\n")
        runner.chmod(0o755)
        task = self.epic(f"| V1 | RED | `{runner} tests/` | exit non-zero | — |\n")
        code, out, _ = self.run_cli("red", task)
        self.assertEqual(code, 1)
        self.assertIn("V1 RED FAIL", out)
        self.assertIn(self.REASON, out)
        row = self.evidence()["runs"]["red"]["rows"][0]
        self.assertEqual(row["outcome"], "FAIL")
        self.assertEqual(row["reason"], self.REASON)

    def test_mvls_ar_01_independent_red_rows_do_not_leak_validation_state(self) -> None:
        """[MVLS-AR-01] Valid and invalid RED rows in same task remain isolated."""
        valid = 'python3 -c \'import sys; sys.stdout.write("=== 1 failed in 0.01s ===\\n"); sys.exit(1)\''
        invalid = 'python3 -c \'import sys; sys.stdout.write("collected 0 items\\n"); sys.exit(5)\''
        r1 = self.write("bin1/pytest", f"#!/bin/sh\n{valid}\n")
        r2 = self.write("bin2/pytest", f"#!/bin/sh\n{invalid}\n")
        r1.chmod(0o755)
        r2.chmod(0o755)
        rows = (f"| V1 | RED | `{r1} valid.py` | exit non-zero | — |\n"
                f"| V2 | RED | `{r2} invalid.py` | exit non-zero | — |\n")
        task = self.epic(rows)
        code, _out, _ = self.run_cli("red", task)
        self.assertEqual(code, 1)
        by_id = {r["id"]: r for r in self.evidence()["runs"]["red"]["rows"]}
        self.assertEqual(by_id["V1"]["outcome"], "PASS")
        self.assertEqual(by_id["V2"]["outcome"], "FAIL")
        self.assertEqual(by_id["V2"]["reason"], self.REASON)

    def test_mvls_fr_01_wrapper_exit_rewriting_fails_red(self) -> None:
        """[MVLS-FR-01] Wrapper rewriting exit code to 1 still fails on forbidden markers."""
        cmd = 'python3 -c \'import sys; sys.stderr.write("ERROR: file or directory not found\\n"); sys.exit(4)\''
        runner = self.write("pytest", f"#!/bin/sh\n{cmd}\n")
        runner.chmod(0o755)
        task = self.epic(f"| V1 | RED | `{runner} missing.py \\|\\| exit 1` | exit 1 | — |\n")
        code, _out, _ = self.run_cli("red", task)
        self.assertEqual(code, 1)
        row = self.evidence()["runs"]["red"]["rows"][0]
        self.assertEqual(row["outcome"], "FAIL")
        self.assertEqual(row["reason"], self.REASON)

    def test_mvls_fr_02_ambiguous_exit_1_without_failure_summary_fails_red(self) -> None:
        """[MVLS-FR-02] Exit 1 without positive failed/error summary fails RED."""
        cmd = 'python3 -c \'import sys; sys.stderr.write("syntax error or crash\\n"); sys.exit(1)\''
        runner = self.write("pytest", f"#!/bin/sh\n{cmd}\n")
        runner.chmod(0o755)
        task = self.epic(f"| V1 | RED | `{runner} bad.py` | exit 1 | — |\n")
        code, _out, _ = self.run_cli("red", task)
        self.assertEqual(code, 1)
        row = self.evidence()["runs"]["red"]["rows"][0]
        self.assertEqual(row["outcome"], "FAIL")
        self.assertEqual(row["reason"], self.REASON)

    def test_mvls_fr_06_active_task_tampering_aborts_without_evidence(self) -> None:
        """[MVLS-FR-06] Tampered active task core sections abort with TASK_TAMPERED_ERROR."""
        task = self.epic("| V1 | RED | `false` | exit non-zero | — |\n")
        # Create active features task and tamper with its Verification table
        self.write(f".devtool/features/{Path(TASK).name}",
                   task_text("| V1 | RED | `true` | exit 0 | — |\n"))
        code, _out, err = self.run_cli("red", task)
        self.assertEqual(code, 2)
        self.assertIn("TASK_TAMPERED_ERROR", err)
        self.assertFalse((self.root / EVIDENCE).exists())


class D3Nexus_Cli_Integration_Test(RepoCase):
    def test_TCAE_HP_03_d3nexus_zero_setup_env(self) -> None:
        """[TCAE-HP-03] Zero-setup d3nexus CLI execution inside Verification rows."""
        sample_doc = (
            "# Sample Doc\n\n"
            "## Table of Contents\n\n"
            "- [Sample Doc](#sample-doc)\n"
            "- [Overview](#overview)\n\n"
            "## Overview\n\n"
            "Content.\n"
        )
        doc = self.write(".devtool/epic/sample/sample.en.md", sample_doc)
        task = self.epic(
            f"| V1 | GREEN | `d3nexus check-doc --require-toc {doc}` | exit 0 | — |\n",
            allowed="- `.devtool/epic/sample/sample.en.md` (new)",
        )
        code, out, _ = self.run_cli("verify", task)
        self.assertEqual(code, 0)
        self.assertIn("V1 GREEN PASS", out)

    def test_TCAE_AR_01_concurrent_env_isolation(self) -> None:
        """[TCAE-AR-01] Isolated subprocess environment injection without mutating parent os.environ."""
        from run_task_checks import KIT_ROOT, kit_env

        orig_env = dict(os.environ)
        # 1. kit_env returns expected keys without modifying os.environ
        child_env = kit_env()
        self.assertEqual(child_env["D3NEXUS_KIT"], str(KIT_ROOT))
        self.assertTrue(child_env["PATH"].startswith(f"{KIT_ROOT / 'bin'}{os.pathsep}"))
        self.assertEqual(dict(os.environ), orig_env)

        # 2. Subprocess execution sees D3NEXUS_KIT and which d3nexus, while parent env remains clean
        task = self.epic(
            '| V1 | GREEN | `test -n "$D3NEXUS_KIT" && which d3nexus` | exit 0 | — |\n'
        )
        code, out, _ = self.run_cli("verify", task)
        self.assertEqual(code, 0)
        self.assertIn("V1 GREEN PASS", out)
        self.assertEqual(dict(os.environ), orig_env)

    def test_EVI_EC_02_ensure_output_dirs_creates_parent_directories(self) -> None:
        """[EVI-EC-02] Task runner automatically creates parent directories for JUnit XML output flags."""
        from run_task_checks import ensure_output_dirs

        nested_junit = self.root / ".devtool/evidence/nested/junit"
        self.assertFalse(nested_junit.exists())

        cmd = "python3 -m pytest tests/ --junitxml=.devtool/evidence/nested/junit/report.xml"
        ensure_output_dirs(cmd, self.root)
        self.assertTrue(nested_junit.is_dir())

        nested_node = self.root / "build/test-results/node"
        self.assertFalse(nested_node.exists())
        cmd_node = "node --test --test-reporter-destination=build/test-results/node/report.xml"
        ensure_output_dirs(cmd_node, self.root)
        self.assertTrue(nested_node.is_dir())

        # Integrated verification row execution creates dir before subprocess runs
        nested_runner = self.root / ".devtool/evidence/runner/sub"
        self.assertFalse(nested_runner.exists())
        task2 = self.epic(
            '| V1 | GREEN | `python3 -c "import pathlib; pathlib.Path(\'.devtool/evidence/runner/sub/report.xml\').write_text(\'ok\')" --junitxml=.devtool/evidence/runner/sub/report.xml` | exit 0 | — |\n',
            allowed="- `.devtool/evidence/runner/sub/report.xml` (new)",
        )
        code2, out2, _ = self.run_cli("verify", task2)
        self.assertEqual(code2, 0)
        self.assertTrue(nested_runner.is_dir())
        self.assertTrue((nested_runner / "report.xml").exists())

    def test_EVI_HP_01_polyglot_worktree_bootstrap(self) -> None:
        """[EVI-HP-01] Worktree bootstrap executes python-quality.json bootstrap commands and installs polyglot dependencies."""
        from run_task_checks import KIT_ROOT

        detect_script = KIT_ROOT / "skills/dev-implementation/resources/scripts/detect_project_type.sh"
        bootstrap_script = KIT_ROOT / "skills/dev-implementation/resources/scripts/bootstrap_worktree.sh"

        self.write("pyproject.toml", "[project]\nname = 'demo'\n")
        self.write("package.json", '{"name": "demo"}\n')
        manifest_content = json.dumps({
            "schema_version": 1,
            "bootstrap": [
                ["python3", "-c", "import sys; print('CUSTOM_PYTHON_BOOTSTRAP_EXECUTED')"]
            ],
            "capabilities": {},
            "profiles": {"pr": [], "epic": []}
        })
        self.write(".agents/quality/python-quality.json", manifest_content)

        # 1. detect_project_type.sh --all outputs "python web"
        res_detect = subprocess.run(
            ["bash", str(detect_script), "--all", str(self.root)],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(res_detect.stdout.strip(), "python web")

        # 2. bootstrap_worktree.sh executes python bootstrap commands and npm install
        mock_bin = self.root / "mock_bin"
        mock_bin.mkdir(parents=True, exist_ok=True)
        mock_npm = mock_bin / "npm"
        mock_npm.write_text("#!/usr/bin/env bash\necho 'MOCK_NPM_INSTALL_EXECUTED'\nexit 0\n", encoding="utf-8")
        mock_npm.chmod(0o755)

        test_env = dict(os.environ)
        test_env["PATH"] = f"{mock_bin}{os.pathsep}{test_env.get('PATH', '')}"

        res_boot = subprocess.run(
            ["bash", str(bootstrap_script), str(self.root)],
            capture_output=True,
            text=True,
            env=test_env,
        )
        self.assertEqual(res_boot.returncode, 0, f"Bootstrap failed: {res_boot.stderr}\n{res_boot.stdout}")
        self.assertIn("CUSTOM_PYTHON_BOOTSTRAP_EXECUTED", res_boot.stdout)
        self.assertIn("MOCK_NPM_INSTALL_EXECUTED", res_boot.stdout)
        self.assertIn("Worktree bootstrap complete", res_boot.stdout)




def test_TCAE_HP_03_d3nexus_zero_setup_env() -> None:
    test = D3Nexus_Cli_Integration_Test()
    test.setUp()
    try:
        test.test_TCAE_HP_03_d3nexus_zero_setup_env()
    finally:
        test.tearDown()


if __name__ == "__main__":
    unittest.main()
