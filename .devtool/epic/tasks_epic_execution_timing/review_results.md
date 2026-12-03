# Cross-Model Review: tasks_epic_execution_timing

## Round 1

- **Date**: 2026-12-03T23:55:05Z
- **SHA**: e5fba827aac7a550eb4f2c443beb4ef054eac89c
- **Base**: main
- **CLI**: agy
- **Model**: claude-opus-5-5-high
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Raw log**: `build/reviews/tasks_epic_execution_timing_code_round1_e5fba82.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | skills/check-tasks/resources/scripts/check_tasks.py:4708 | unanchored `re.search(rf"{re.escape(v)}.*-design", entry.name)` matches other epics' specs (`auth`→`oauth-refresh-design`, `refresh_session`→`refresh-session-schedule-design`), so `min()` reports a wrong, far-earlier `started_at`/`duration_seconds`. Proposed: replace with `re.fullmatch(rf"(?:\d{{4}}-\d{{2}}-\d{{2}}-)?{re.escape(v)}-design(?:\.[a-z]{{2}})?\.md", entry.name)` and add a negative-collision case to tests/test_teet_harvester_timing.py asserting an unrelated `*-oauth-*-design.md` with an older mtime does not change `started_at`. | fixed in e522e5c2 |

Raw output:

```text
Verdict: CHANGES REQUIRED
```
