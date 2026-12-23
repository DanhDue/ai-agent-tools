"""Unit and integration tests for observation log search, archival close, and schema guardrails."""

from __future__ import annotations

from datetime import date
import fcntl
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
D3NEXUS_BIN = REPO_ROOT / "bin" / "d3nexus"
OBS_TOOLS_SCRIPT = REPO_ROOT / "scripts" / "observation_log_tools.py"
RESUME_CONTEXT_SCRIPT = REPO_ROOT / "scripts" / "resume_context.py"
VERIFY_SH = REPO_ROOT / "scripts" / "verify.sh"
FINISHING_SKILL_MD = (
    REPO_ROOT / "skills" / "finishing-a-development-branch" / "SKILL.md"
)
WEEKLY_REVIEW_MD = (
    REPO_ROOT / "skills" / "task-observer" / "references" / "weekly-review.md"
)


def _make_valid_obs(
    obs_id: int,
    *,
    title: str = "Sample observation title",
    status: str = "open",
    obs_type: str = "open-source",
    skill_yaml: str = "[dev-implementation, dev-lifecycle]",
    siblings_checked: str = '"dev-lifecycle-core: dev-implementation, dev-lifecycle — shared"',
    area: str = "Stage 3 orchestration",
    obs_date: str = "2026-12-07",
    parked_until: str = "",
    resolved: str = "",
    resolution: str = "",
    body: str = "**Issue:** Something happened.\n\n**Suggested improvement:** Fix it.\n\n**Principle:** Keep invariants mechanical.\n",
) -> str:
    pu_line = f"parked_until: {parked_until}" if parked_until else "parked_until:"
    res_date_line = f"resolved: {resolved}" if resolved else "resolved:"
    res_line = f"resolution: {resolution}" if resolution else "resolution:"
    return (
        "---\n"
        f"id: {obs_id}\n"
        f"title: {title}\n"
        f"status: {status}\n"
        f"type: {obs_type}\n"
        f"skill: {skill_yaml}\n"
        "proposes_skill: []\n"
        f"siblings_checked: {siblings_checked}\n"
        f"area: {area}\n"
        f"date: {obs_date}\n"
        "session_context: Unit test context\n"
        f"{pu_line}\n"
        f"{res_date_line}\n"
        f"{res_line}\n"
        "---\n\n"
        f"{body}"
    )


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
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
    ).stdout


def _run_cmd(
    cmd: list[str],
    *,
    cwd: Path = REPO_ROOT,
    env_overrides: dict[str, str | None] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env.pop("D3NEXUS_OBS_LOG", None)
    env.pop("D3NEXUS_OBS_DIR", None)
    env.pop("VERIFY_SH_ACTIVE", None)
    if env_overrides:
        for k, v in env_overrides.items():
            if v is None:
                env.pop(k, None)
            else:
                env[k] = v
    return subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


class TestObsSearch:
    """Tests for `d3nexus obs-search` and `observation_log_tools.py search`."""

    def test_search_ranks_title_above_body_and_formats_output(
        self, tmp_path: Path
    ) -> None:
        log_dir = tmp_path / "observation-log"
        (log_dir / "archive").mkdir(parents=True)
        (log_dir / "0010-body-mention-only.md").write_text(
            _make_valid_obs(
                10,
                title="Unrelated worker slot issue",
                skill_yaml="[dev-implementation]",
                body="**Issue:** Saw an eligibility failure once in logs.\n",
            ),
            encoding="utf-8",
        )
        (log_dir / "0025-agy-eligibility-rotation.md").write_text(
            _make_valid_obs(
                25,
                title="Eligibility failure in agy candidate walk",
                skill_yaml="\n  - cross-model-review\n  - dev-config",
                body="**Issue:** Eligibility check failed during review.\n",
            ),
            encoding="utf-8",
        )

        proc = _run_cmd(
            [
                sys.executable,
                str(D3NEXUS_BIN),
                "obs-search",
                "eligibility",
                "--log-dir",
                str(log_dir),
            ]
        )
        assert proc.returncode == 0, proc.stderr
        lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("#")]
        assert len(lines) == 2
        assert lines[0].startswith(
            "#0025 [open] [cross-model-review, dev-config] Eligibility failure in agy candidate walk — "
        )
        assert lines[0].endswith("0025-agy-eligibility-rotation.md")
        assert lines[1].startswith("#0010 [open] [dev-implementation]")

    def test_search_filters_by_status_skill_and_include_archive(
        self, tmp_path: Path
    ) -> None:
        log_dir = tmp_path / "observation-log"
        arch_dir = log_dir / "archive"
        arch_dir.mkdir(parents=True)
        (log_dir / "0001-open-item.md").write_text(
            _make_valid_obs(
                1, title="Token quota probe", skill_yaml="[check-quota, dev-config]"
            ),
            encoding="utf-8",
        )
        (log_dir / "0002-parked-item.md").write_text(
            _make_valid_obs(
                2,
                title="Token quota dashboard follow-up",
                status="parked",
                skill_yaml="[dev-lifecycle]",
                parked_until='"Upstream epic lands"',
            ),
            encoding="utf-8",
        )
        (arch_dir / "0003-archived-item.md").write_text(
            _make_valid_obs(
                3,
                title="Token quota archive fix",
                status="actioned",
                skill_yaml="[check-quota]",
                resolved="2026-12-01",
                resolution='"Fixed in 1.37"',
            ),
            encoding="utf-8",
        )

        # Status filter
        res_parked = _run_cmd(
            [
                sys.executable,
                str(D3NEXUS_BIN),
                "obs-search",
                "quota",
                "--status",
                "parked",
                "--log-dir",
                str(log_dir),
            ]
        )
        assert res_parked.returncode == 0, res_parked.stderr
        matches = [ln for ln in res_parked.stdout.splitlines() if ln.startswith("#")]
        assert len(matches) == 1 and matches[0].startswith("#0002 [parked]")

        # Skill filter (accepts optional d3nexus: prefix)
        res_skill = _run_cmd(
            [
                sys.executable,
                str(D3NEXUS_BIN),
                "obs-search",
                "quota",
                "--skill",
                "d3nexus:check-quota",
                "--log-dir",
                str(log_dir),
            ]
        )
        assert res_skill.returncode == 0, res_skill.stderr
        matches_skill = [
            ln for ln in res_skill.stdout.splitlines() if ln.startswith("#")
        ]
        assert len(matches_skill) == 1 and matches_skill[0].startswith("#0001")

        # Include archive
        res_arch = _run_cmd(
            [
                sys.executable,
                str(D3NEXUS_BIN),
                "obs-search",
                "quota",
                "--include-archive",
                "--log-dir",
                str(log_dir),
            ]
        )
        assert res_arch.returncode == 0, res_arch.stderr
        matches_arch = [ln for ln in res_arch.stdout.splitlines() if ln.startswith("#")]
        assert {ln[:5] for ln in matches_arch} == {"#0001", "#0002", "#0003"}

    def test_search_independent_existence_check_rejects_missing_or_empty_dir(
        self, tmp_path: Path
    ) -> None:
        missing = tmp_path / "does-not-exist"
        res_missing = _run_cmd(
            [
                sys.executable,
                str(D3NEXUS_BIN),
                "obs-search",
                "anything",
                "--log-dir",
                str(missing),
            ]
        )
        assert res_missing.returncode != 0
        assert (
            "not found" in res_missing.stderr.lower()
            or "missing" in res_missing.stderr.lower()
        )

        empty = tmp_path / "empty-log"
        empty.mkdir()
        res_empty = _run_cmd(
            [
                sys.executable,
                str(D3NEXUS_BIN),
                "obs-search",
                "anything",
                "--log-dir",
                str(empty),
            ]
        )
        assert res_empty.returncode != 0
        assert (
            "empty" in res_empty.stderr.lower()
            or "0 observation" in res_empty.stderr.lower()
        )

        # Populated log with 0 keyword hits must succeed (exit 0)
        populated = tmp_path / "populated-log"
        populated.mkdir()
        (populated / "0001-valid.md").write_text(
            _make_valid_obs(1, title="Real observation"), encoding="utf-8"
        )
        res_zero_hits = _run_cmd(
            [
                sys.executable,
                str(D3NEXUS_BIN),
                "obs-search",
                "zzzznonexistentkeyword",
                "--log-dir",
                str(populated),
            ]
        )
        assert res_zero_hits.returncode == 0, res_zero_hits.stderr
        assert [
            ln for ln in res_zero_hits.stdout.splitlines() if ln.startswith("#")
        ] == []

    def test_search_resolves_log_dir_from_env_and_linked_worktree(
        self, tmp_path: Path
    ) -> None:
        repo = tmp_path / "primary_repo"
        repo.mkdir()
        _git(repo, "init", "-q")
        (repo / "README.md").write_text("hi\n", encoding="utf-8")
        _git(repo, "add", "README.md")
        _git(repo, "commit", "-q", "-m", "init")

        obs_log = repo / "skill-observations" / "observation-log"
        obs_log.mkdir(parents=True)
        (obs_log / "0042-worktree-shared-obs.md").write_text(
            _make_valid_obs(42, title="Worktree shared observation lookup"),
            encoding="utf-8",
        )

        wt = tmp_path / "linked_wt"
        _git(repo, "worktree", "add", "-q", "-b", "feat/test", str(wt))

        # From linked worktree, resolves primary_repo/skill-observations/observation-log
        proc_wt = _run_cmd(
            [sys.executable, str(D3NEXUS_BIN), "obs-search", "worktree"],
            cwd=wt,
        )
        assert proc_wt.returncode == 0, proc_wt.stderr
        assert "#0042 [open]" in proc_wt.stdout

        # D3NEXUS_OBS_LOG overrides git-common-dir
        override_log = tmp_path / "env_override_log"
        override_log.mkdir()
        (override_log / "0099-env-override.md").write_text(
            _make_valid_obs(99, title="Env override worktree target"),
            encoding="utf-8",
        )
        proc_env = _run_cmd(
            [sys.executable, str(D3NEXUS_BIN), "obs-search", "worktree"],
            cwd=wt,
            env_overrides={"D3NEXUS_OBS_LOG": str(override_log)},
        )
        assert proc_env.returncode == 0, proc_env.stderr
        assert "#0099 [open]" in proc_env.stdout
        assert "#0042" not in proc_env.stdout


class TestObsCloseAndResumeContext:
    """Tests for `d3nexus obs-close` and `resume_context.py --close-obs`."""

    def test_obs_close_updates_frontmatter_clears_parked_moves_and_bumps_id_floor(
        self, tmp_path: Path
    ) -> None:
        log_dir = tmp_path / "observation-log"
        arch_dir = log_dir / "archive"
        arch_dir.mkdir(parents=True)
        (arch_dir / ".id-floor").write_text("50\n", encoding="utf-8")

        (log_dir / "0035-first-obs.md").write_text(
            _make_valid_obs(35, title="First resolved item"),
            encoding="utf-8",
        )
        (log_dir / "2080-parked-obs.md").write_text(
            _make_valid_obs(
                2080,
                title="Previously parked item",
                status="parked",
                parked_until='"Wait for upstream merge"',
                body="**Issue:** Keep body verbatim.\n",
            ),
            encoding="utf-8",
        )

        proc = _run_cmd(
            [
                sys.executable,
                str(D3NEXUS_BIN),
                "obs-close",
                "#0035, 2080",
                "--resolution",
                "Delivered in gate4_throughput (8021a147)",
                "--log-dir",
                str(log_dir),
            ]
        )
        assert proc.returncode == 0, proc.stderr

        assert not (log_dir / "0035-first-obs.md").exists()
        assert not (log_dir / "2080-parked-obs.md").exists()

        arch_35 = (arch_dir / "0035-first-obs.md").read_text(encoding="utf-8")
        arch_2080 = (arch_dir / "2080-parked-obs.md").read_text(encoding="utf-8")
        today_iso = date.today().isoformat()

        assert "status: actioned\n" in arch_35
        assert f"resolved: {today_iso}\n" in arch_35
        assert 'resolution: "Delivered in gate4_throughput (8021a147)"\n' in arch_35

        assert "status: actioned\n" in arch_2080
        assert "parked_until:\n" in arch_2080
        resolution_line = next(
            line for line in arch_2080.splitlines() if line.startswith("resolution:")
        )
        assert resolution_line.endswith('(was parked until: Wait for upstream merge)"')
        assert "**Issue:** Keep body verbatim." in arch_2080
        assert (arch_dir / ".id-floor").read_text(encoding="utf-8").strip() == "2080"

        # Preserves higher existing .id-floor on subsequent lower-ID close
        (arch_dir / ".id-floor").write_text("3000\n", encoding="utf-8")
        (log_dir / "0036-second-obs.md").write_text(
            _make_valid_obs(36, title="Second item"), encoding="utf-8"
        )
        proc2 = _run_cmd(
            [
                sys.executable,
                str(D3NEXUS_BIN),
                "obs-close",
                "36",
                "--resolution",
                "Delivered Rust profile",
                "--log-dir",
                str(log_dir),
            ]
        )
        assert proc2.returncode == 0, proc2.stderr
        assert (arch_dir / ".id-floor").read_text(encoding="utf-8").strip() == "3000"

    def test_obs_close_aborts_atomically_on_missing_id(self, tmp_path: Path) -> None:
        log_dir = tmp_path / "observation-log"
        (log_dir / "archive").mkdir(parents=True)
        (log_dir / "0035-valid.md").write_text(
            _make_valid_obs(35, title="Valid item"), encoding="utf-8"
        )

        proc = _run_cmd(
            [
                sys.executable,
                str(D3NEXUS_BIN),
                "obs-close",
                "35,9999",
                "--resolution",
                "Should not partially apply",
                "--log-dir",
                str(log_dir),
            ]
        )
        assert proc.returncode != 0
        assert "9999" in proc.stderr
        # 0035 must remain open in observation-log/
        assert (log_dir / "0035-valid.md").exists()
        assert not (log_dir / "archive" / "0035-valid.md").exists()
        assert "status: open\n" in (log_dir / "0035-valid.md").read_text(
            encoding="utf-8"
        )

    def test_obs_close_refuses_an_id_shared_by_two_active_files(
        self, tmp_path: Path
    ) -> None:
        log_dir = tmp_path / "observation-log"
        (log_dir / "archive").mkdir(parents=True)
        names = ("0035-mine.md", "0035-other-session.md", "0036-unique.md")
        for name in names:
            (log_dir / name).write_text(
                _make_valid_obs(int(name[:4])), encoding="utf-8"
            )

        proc = _run_cmd(
            [
                sys.executable,
                str(D3NEXUS_BIN),
                "obs-close",
                "36,35",
                "--resolution",
                "Must not close the other session's file",
                "--log-dir",
                str(log_dir),
            ]
        )
        assert proc.returncode == 2, proc.stdout + proc.stderr
        assert "0035-mine.md" in proc.stderr
        assert "0035-other-session.md" in proc.stderr
        for name in names:
            assert "status: open\n" in (log_dir / name).read_text(encoding="utf-8")
        assert sorted(p.name for p in (log_dir / "archive").iterdir()) == []

    def test_resume_context_complete_with_close_obs_uses_milestone_summary(
        self, tmp_path: Path
    ) -> None:
        repo = tmp_path / "ai-agent-tools"
        repo.mkdir()
        _git(repo, "init", "-q")
        (repo / "README.md").write_text("root\n", encoding="utf-8")
        _git(repo, "add", "README.md")
        _git(repo, "commit", "-q", "-m", "init")

        obs_log = repo / "skill-observations" / "observation-log"
        (obs_log / "archive").mkdir(parents=True)
        (obs_log / "0048-queued-epic.md").write_text(
            _make_valid_obs(48, title="Queued epic R7 fix"),
            encoding="utf-8",
        )

        # Checkpoint mode must NOT close observations prematurely
        res_ckpt = _run_cmd(
            [
                sys.executable,
                str(RESUME_CONTEXT_SCRIPT),
                "--complete",
                "--checkpoint",
                "sample_epic",
                "Mid-epic checkpoint",
                "--close-obs",
                "48",
            ],
            cwd=repo,
            env_overrides={"D3NEXUS_OBS_LOG": str(obs_log)},
        )
        assert res_ckpt.returncode == 0, res_ckpt.stderr
        assert (obs_log / "0048-queued-epic.md").exists()

        # Real --complete closes observation with milestone summary as default resolution
        milestone = "Delivered queued epic packaging and hygiene guardrails"
        res_done = _run_cmd(
            [
                sys.executable,
                str(RESUME_CONTEXT_SCRIPT),
                "--complete",
                "sample_epic",
                milestone,
                "--close-obs",
                "#0048",
            ],
            cwd=repo,
            env_overrides={"D3NEXUS_OBS_LOG": str(obs_log)},
        )
        assert res_done.returncode == 0, res_done.stderr
        assert not (obs_log / "0048-queued-epic.md").exists()
        archived = (obs_log / "archive" / "0048-queued-epic.md").read_text(
            encoding="utf-8"
        )
        assert "status: actioned\n" in archived
        assert f'resolution: "{milestone}"\n' in archived

    def test_finishing_skill_documents_close_obs_in_pre_finish_hook(self) -> None:
        text = FINISHING_SKILL_MD.read_text(encoding="utf-8")
        assert "--close-obs" in text


class TestObservationSchemaCheck:
    """Tests for `observation_log_tools.py check` and `scripts/verify.sh` integration."""

    def test_valid_log_passes_check(self, tmp_path: Path) -> None:
        log_dir = tmp_path / "observation-log"
        (log_dir / "archive").mkdir(parents=True)
        (log_dir / "0001-inline-skill-list.md").write_text(
            _make_valid_obs(1, skill_yaml="[dev-lifecycle, dev-implementation]"),
            encoding="utf-8",
        )
        (log_dir / "0002-block-skill-list-and-parked.md").write_text(
            _make_valid_obs(
                2,
                status="parked",
                obs_type="internal",
                skill_yaml="\n  - dev-designer",
                parked_until='"Upstream dependency lands"',
            ),
            encoding="utf-8",
        )

        proc = _run_cmd(
            [sys.executable, str(OBS_TOOLS_SCRIPT), "check", "--log-dir", str(log_dir)]
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert "checked 2" in proc.stdout

    def test_missing_observation_log_skips_cleanly_in_temp_repo(
        self, tmp_path: Path
    ) -> None:
        temp_repo = tmp_path / "temp_repo"
        temp_repo.mkdir()
        _git(temp_repo, "init", "-q")

        proc = _run_cmd([sys.executable, str(OBS_TOOLS_SCRIPT), "check"], cwd=temp_repo)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert "ok   observation-log not present (skipped)" in proc.stdout

    @pytest.mark.parametrize(
        ("filename", "content", "expected_reason"),
        [
            (
                "2026-11-25-visual-companion-owner-pid-reap.md",
                _make_valid_obs(2026),
                "filename",
            ),
            (
                "0035_underscore_name.md",
                _make_valid_obs(35),
                "filename",
            ),
            (
                "0035-no-frontmatter.md",
                "# Heading without YAML frontmatter\n",
                "frontmatter",
            ),
            (
                "0035-id-mismatch.md",
                _make_valid_obs(99),
                "id",
            ),
            (
                "0035-empty-title.md",
                _make_valid_obs(35, title='""'),
                "title",
            ),
            (
                "0035-bad-status.md",
                _make_valid_obs(35, status="resolved"),
                "status",
            ),
            (
                "0035-unarchived-actioned.md",
                _make_valid_obs(
                    35,
                    status="actioned",
                    resolved="2026-12-01",
                    resolution='"Done"',
                ),
                "archive",
            ),
            (
                "0035-bad-type.md",
                _make_valid_obs(35, obs_type="public"),
                "type",
            ),
            (
                "0035-scalar-skill.md",
                _make_valid_obs(35, skill_yaml="dev-brainstorming"),
                "skill",
            ),
            (
                "0035-empty-siblings.md",
                _make_valid_obs(35, siblings_checked='""'),
                "siblings_checked",
            ),
            (
                "0035-bad-date.md",
                _make_valid_obs(35, obs_date="12-07-2026"),
                "date",
            ),
            (
                "0035-parked-missing-condition.md",
                _make_valid_obs(35, status="parked", parked_until=""),
                "parked_until",
            ),
            (
                "0035-open-with-parked-until.md",
                _make_valid_obs(35, status="open", parked_until='"Some condition"'),
                "parked_until",
            ),
        ],
    )
    def test_schema_violations_rejected(
        self,
        tmp_path: Path,
        filename: str,
        content: str,
        expected_reason: str,
    ) -> None:
        log_dir = tmp_path / "observation-log"
        log_dir.mkdir(parents=True)
        (log_dir / filename).write_text(content, encoding="utf-8")

        proc = _run_cmd(
            [sys.executable, str(OBS_TOOLS_SCRIPT), "check", "--log-dir", str(log_dir)]
        )
        assert proc.returncode == 1
        combined = (proc.stdout + proc.stderr).lower()
        assert filename.lower() in combined
        assert expected_reason.lower() in combined

    def test_duplicate_ids_warn_without_failing_the_check(self, tmp_path: Path) -> None:
        log_dir = tmp_path / "observation-log"
        log_dir.mkdir(parents=True)
        for name in ("2150-first.md", "2150-second.md"):
            (log_dir / name).write_text(_make_valid_obs(2150), encoding="utf-8")

        proc = _run_cmd(
            [sys.executable, str(OBS_TOOLS_SCRIPT), "check", "--log-dir", str(log_dir)]
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert (
            "WARN duplicate observation id 2150: 2150-first.md, 2150-second.md"
            in proc.stdout
        )
        assert "FAIL" not in proc.stdout
        assert "checked 2" in proc.stdout

    def test_duplicate_ids_do_not_hide_a_schema_error(self, tmp_path: Path) -> None:
        log_dir = tmp_path / "observation-log"
        log_dir.mkdir(parents=True)
        for name in ("2150-first.md", "2150-second.md"):
            (log_dir / name).write_text(_make_valid_obs(2150), encoding="utf-8")
        (log_dir / "0036-no-frontmatter.md").write_text(
            "# Heading without YAML frontmatter\n", encoding="utf-8"
        )

        proc = _run_cmd(
            [sys.executable, str(OBS_TOOLS_SCRIPT), "check", "--log-dir", str(log_dir)]
        )
        assert proc.returncode == 1, proc.stdout + proc.stderr
        assert "WARN duplicate observation id 2150:" in proc.stdout
        assert "FAIL 0036-no-frontmatter.md" in proc.stdout

    @staticmethod
    def _log_with_a_schema_error_and_a_duplicate(tmp_path: Path) -> Path:
        log_dir = tmp_path / "skill-observations" / "observation-log"
        log_dir.mkdir(parents=True)
        for day in (25, 26, 27, 28, 29):
            (log_dir / f"2026-11-{day}-bad-date-prefix.md").write_text(
                f"---\ndate: 2026-11-{day}\nskill: dev-brainstorming\n---\n",
                encoding="utf-8",
            )
        for name in ("0035-mine.md", "0035-other-session.md"):
            (log_dir / name).write_text(_make_valid_obs(35), encoding="utf-8")
        return log_dir

    def test_verify_sh_reports_a_malformed_shared_log_as_warnings(
        self, tmp_path: Path
    ) -> None:
        """The log is outside git and every session writes to it, so it cannot fail this gate."""
        log_dir = self._log_with_a_schema_error_and_a_duplicate(tmp_path)
        proc = _run_cmd(
            ["bash", str(VERIFY_SH), "--static-only", "--quiet"],
            cwd=REPO_ROOT,
            env_overrides={"D3NEXUS_OBS_LOG": str(log_dir)},
        )
        lines = proc.stdout.splitlines()
        assert any(line.startswith("  ok   == 10b.") for line in lines), proc.stdout
        warnings = [line for line in lines if line.lstrip().startswith("WARN")]
        assert any("2026-11-25-bad-date-prefix.md" in line for line in warnings)
        assert any("duplicate observation id 0035" in line for line in warnings)
        assert any("d3nexus obs-check" in line for line in warnings)
        assert len(warnings) == 26, proc.stdout
        assert "more warning lines" in warnings[-1]

    def test_verify_sh_fails_when_the_named_log_is_missing(
        self, tmp_path: Path
    ) -> None:
        proc = _run_cmd(
            ["bash", str(VERIFY_SH), "--static-only", "--quiet"],
            cwd=REPO_ROOT,
            env_overrides={"D3NEXUS_OBS_LOG": str(tmp_path / "missing")},
        )
        assert proc.returncode != 0
        assert any(
            line.startswith("  FAIL == 10b.") for line in proc.stdout.splitlines()
        ), proc.stdout

    @pytest.mark.parametrize(
        ("extra_args", "expected_rc", "marker"),
        [([], 1, "FAIL"), (["--warn-only"], 0, "WARN")],
    )
    def test_check_reports_an_undecodable_file_as_a_schema_error(
        self, tmp_path: Path, extra_args: list[str], expected_rc: int, marker: str
    ) -> None:
        log_dir = tmp_path / "observation-log"
        log_dir.mkdir()
        (log_dir / "0012-truncated.md").write_bytes(b"---\nid: 12\ntitle: \xc3")
        proc = _run_cmd(
            [
                sys.executable,
                str(OBS_TOOLS_SCRIPT),
                "check",
                *extra_args,
                "--log-dir",
                str(log_dir),
            ]
        )
        assert proc.returncode == expected_rc, proc.stdout + proc.stderr
        assert f"  {marker} 0012-truncated.md: unreadable file" in proc.stdout
        assert "Traceback" not in proc.stderr

    def test_check_warn_only_reports_schema_errors_without_failing(
        self, tmp_path: Path
    ) -> None:
        log_dir = self._log_with_a_schema_error_and_a_duplicate(tmp_path)
        proc = _run_cmd(
            [
                sys.executable,
                str(OBS_TOOLS_SCRIPT),
                "check",
                "--warn-only",
                "--log-dir",
                str(log_dir),
            ]
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert "  WARN 2026-11-25-bad-date-prefix.md" in proc.stdout
        assert "FAIL" not in proc.stdout
        assert "d3nexus obs-check" in proc.stdout

    def test_check_warn_only_still_fails_on_a_missing_explicit_log(
        self, tmp_path: Path
    ) -> None:
        proc = _run_cmd(
            [
                sys.executable,
                str(OBS_TOOLS_SCRIPT),
                "check",
                "--warn-only",
                "--log-dir",
                str(tmp_path / "missing"),
            ]
        )
        assert proc.returncode == 2
        assert "check:" in proc.stderr

    def test_obs_check_is_strict_and_reads_the_pinned_log(self, tmp_path: Path) -> None:
        log_dir = self._log_with_a_schema_error_and_a_duplicate(tmp_path)
        cmd = [sys.executable, str(D3NEXUS_BIN), "obs-check"]
        pinned: dict[str, str | None] = {"D3NEXUS_OBS_DIR": str(log_dir.parent)}

        proc = _run_cmd(cmd, cwd=tmp_path, env_overrides=pinned)
        assert proc.returncode == 1, proc.stdout + proc.stderr
        assert "  FAIL 2026-11-25-bad-date-prefix.md" in proc.stdout

        relaxed = _run_cmd([*cmd, "--warn-only"], cwd=tmp_path, env_overrides=pinned)
        assert relaxed.returncode == 2, relaxed.stdout + relaxed.stderr

        for bad in log_dir.glob("2026-11-*-bad-date-prefix.md"):
            bad.unlink()
        proc = _run_cmd(cmd, cwd=tmp_path, env_overrides=pinned)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert "WARN duplicate observation id 0035" in proc.stdout

    def test_obs_check_fails_when_the_pinned_log_is_missing(
        self, tmp_path: Path
    ) -> None:
        proc = _run_cmd(
            [sys.executable, str(D3NEXUS_BIN), "obs-check"],
            cwd=tmp_path,
            env_overrides={"D3NEXUS_OBS_DIR": str(tmp_path / "missing")},
        )
        assert proc.returncode == 2
        assert "obs-check:" in proc.stderr

    def test_weekly_review_runs_the_strict_check(self) -> None:
        text = WEEKLY_REVIEW_MD.read_text(encoding="utf-8")
        assert "d3nexus obs-check" in text


class TestObsNew:
    """Tests for `d3nexus obs-new` (`observation_log_tools.py new`)."""

    @staticmethod
    def _seeded_log(tmp_path: Path) -> Path:
        log_dir = tmp_path / "observation-log"
        (log_dir / "archive").mkdir(parents=True)
        (log_dir / "0007-seed.md").write_text(_make_valid_obs(7), encoding="utf-8")
        return log_dir

    @staticmethod
    def _obs_new(log_dir: Path, slug: str) -> list[str]:
        return [str(D3NEXUS_BIN), "obs-new", "--slug", slug, "--log-dir", str(log_dir)]

    def test_obs_new_creates_a_schema_valid_file_and_prints_its_path(
        self, tmp_path: Path
    ) -> None:
        log_dir = self._seeded_log(tmp_path)

        proc = _run_cmd(self._obs_new(log_dir, "first-entry"))
        assert proc.returncode == 0, proc.stdout + proc.stderr
        created = log_dir / "0008-first-entry.md"
        assert Path(proc.stdout.strip()) == created
        assert created.read_text(encoding="utf-8").startswith("---\nid: 8\n")
        floor = log_dir / "archive" / ".id-floor"
        assert floor.read_text(encoding="utf-8").strip() == "8"

        check = _run_cmd(
            [sys.executable, str(OBS_TOOLS_SCRIPT), "check", "--log-dir", str(log_dir)]
        )
        assert check.returncode == 0, check.stdout + check.stderr
        assert "checked 2" in check.stdout

    def test_concurrent_obs_new_issues_unique_ids_and_keeps_every_file(
        self, tmp_path: Path
    ) -> None:
        log_dir = self._seeded_log(tmp_path)
        writers = 12
        procs: list[subprocess.Popen[str]] = []
        try:
            # Hold the kit lock so every writer is queued on it before the first one runs.
            with (log_dir / ".obs.lock").open("a+", encoding="utf-8") as lock_fh:
                fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
                procs = [
                    subprocess.Popen(
                        self._obs_new(log_dir, "same-slug"),
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True,
                    )
                    for _ in range(writers)
                ]
                with pytest.raises(subprocess.TimeoutExpired):
                    procs[0].wait(timeout=1.0)
                assert all(proc.poll() is None for proc in procs)
            results = [proc.communicate(timeout=60) for proc in procs]
        finally:
            for proc in procs:
                if proc.poll() is None:
                    proc.kill()

        assert [proc.returncode for proc in procs] == [0] * writers, results
        printed = sorted(Path(out.strip()).name for out, _err in results)
        expected = [f"{n:04d}-same-slug.md" for n in range(8, 8 + writers)]
        assert printed == expected
        assert sorted(p.name for p in log_dir.glob("*-same-slug.md")) == expected
        for name in expected:
            text = (log_dir / name).read_text(encoding="utf-8")
            assert text.startswith(f"---\nid: {int(name[:4])}\n")
        floor = log_dir / "archive" / ".id-floor"
        assert floor.read_text(encoding="utf-8").strip() == str(7 + writers)

    @pytest.mark.parametrize("blocker", ["dangling_symlink", "directory"])
    def test_obs_new_never_writes_through_an_existing_path(
        self, tmp_path: Path, blocker: str
    ) -> None:
        log_dir = self._seeded_log(tmp_path)
        taken = log_dir / "0008-taken.md"
        outside = tmp_path / "outside.md"
        if blocker == "dangling_symlink":
            taken.symlink_to(outside)
        else:
            taken.mkdir()

        proc = _run_cmd(self._obs_new(log_dir, "taken"))
        assert proc.returncode == 0, proc.stdout + proc.stderr
        created = log_dir / "0009-taken.md"
        assert Path(proc.stdout.strip()) == created
        assert created.is_file() and not created.is_symlink()
        assert not outside.exists()
        assert taken.is_symlink() or taken.is_dir()

    def test_obs_new_that_fails_while_writing_leaves_no_file(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        spec = importlib.util.spec_from_file_location(
            "obs_tools_failed_write", OBS_TOOLS_SCRIPT
        )
        assert spec is not None and spec.loader is not None
        tools = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tools)
        log_dir = self._seeded_log(tmp_path)

        def _fail(_obs_id: int, _slug: str) -> str:
            raise OSError("disk full")

        monkeypatch.setattr(tools, "_new_observation_text", _fail)
        with pytest.raises(OSError, match="disk full"):
            tools.create_observation(log_dir, "interrupted")

        assert sorted(p.name for p in log_dir.iterdir() if p.is_file()) == [
            ".obs.lock",
            "0007-seed.md",
        ]

    @pytest.mark.parametrize(
        "slug",
        ["Bad Slug", "../escape", "under_score", "12-19-reads-as-a-date", "", "x.md"],
    )
    def test_obs_new_rejects_a_slug_that_would_fail_the_check(
        self, tmp_path: Path, slug: str
    ) -> None:
        log_dir = self._seeded_log(tmp_path)

        proc = _run_cmd(self._obs_new(log_dir, slug))
        assert proc.returncode == 2, proc.stdout + proc.stderr
        assert "obs-new:" in proc.stderr
        assert sorted(p.name for p in log_dir.iterdir()) == ["0007-seed.md", "archive"]
        assert list((log_dir / "archive").iterdir()) == []
        assert list(tmp_path.iterdir()) == [log_dir]
