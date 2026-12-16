# Antigravity CLI (`agy`) Tool Mapping

Skills speak in actions ("dispatch a subagent", "create a todo", "read a file"). On the Antigravity CLI (`agy`) these resolve to the tools below.

| Action skills request | Antigravity CLI equivalent |
|----------------------|----------------------|
| Dispatch a subagent (`Subagent (general-purpose):` template) | `invoke_subagent` with a built-in `TypeName` — `self` for full-capability work, `research` for read-only |
| Task tracking ("create a todo", "mark complete") | a **task artifact** — `write_to_file` with `IsArtifact: true` and `ArtifactType: "task"` (see [Task tracking](#task-tracking)). **Not** `manage_task`, which manages background processes. |
| Interactive multiple-choice questions | `ask_question` — **turn-ordering rule**: always render prerequisite context summaries, contract warning tables, or Visual Companion offers in a visible message *before* calling `ask_question` (never suspend mid-turn before the user can read the context). |
| Long-lived local companion servers (e.g. Visual Companion) | `run_command` with `IsDaemon: true` and `--foreground` (ephemeral command shells reap background `nohup` children on turn exit). |

## Post-Compaction Background Task Liveness

When context compaction occurs while detached supervisors (`dev_config.py dispatch`, `run_external_review.py`) are running, `manage_task` may report `Status: CANCELED` even though the underlying OS process is still alive and making progress. Before re-dispatching a worker or review:

1. Check live OS processes (`pgrep -fl` matching the `--prompt-file`, `--slot`, or `--epic-dir` arguments).
2. Inspect `$REAL_HOME/.d3nexus/agy_profile_leases.json` for active leases and check target log/worktree modification times.
3. If the process is still alive, wait with `schedule` instead of spawning a duplicate worker or review.

## Task tracking

Antigravity has **no todo tool** (`manage_task` manages background
processes — `list`/`kill`/`status`/`send_input` — it is *not* a checklist). When a
skill says to create a todo list or track tasks, maintain a **task artifact**: a
markdown checklist saved with `write_to_file` (`IsArtifact: true`,
`ArtifactMetadata.ArtifactType: "task"`), edited with `replace_file_content` /
`multi_replace_file_content` as you go.

At the start of any multi-step task, create the task artifact listing every step of
your plan. As you complete each step, edit the artifact to mark it done (`- [x]`).
If the plan changes, update the checklist. Keep it current — it is your source of
truth for what remains; once the conversation gets long, re-read it before starting
each step.
