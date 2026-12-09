# Release Notes: d3nexus v1.44.1

- **Release Date:** December 9, 2026
- **Version:** `1.44.1`
- **Git Tag:** `v1.44.1`, `d3nexus--v1.44.1`

---

## Executive Summary

`v1.44.1` is a bug-fix release for the **Persona Bindings** card of the Tasks Dashboard. Choosing a provider, then a model, then an effort now binds exactly what was chosen: the model list holds that provider's models, the effort list holds only the levels the chosen model accepts, and both lists update as soon as a choice is made. Earlier versions could leave aliases that pair one provider with another provider's model in your persona files. They still appear in the model lists after the upgrade, so remove them as described in section 4.

---

## 1. Switching provider no longer saves the previous provider's model

Before this release, switching a persona to another provider listed the persona's current model first under the new provider and saved it. When the new provider had no catalogue entry for that model, the save also added an alias that paired the new provider with the old provider's model, such as `claude-carbon` → `gemini-4-carbon-medium` or `agy-claude-opus` → `opus`, and that alias stayed in the new provider's model list.

- After a switch, the dashboard lists only the new provider's models.
- When the provider has reported models, from **↻ Rescan** or the Check Quota cache, the dashboard selects and saves the first of them, so a leftover alias from an earlier version is not picked automatically.
- kiro never reports models, and agy reports none for a profile until it is rescanned or its quota is refreshed. In those cases the switch uses the first entry in the list, which can be a leftover alias until you remove it (section 4). Pick the model you want right after switching.

---

## 2. Claude effort levels follow each model, including `max`

The Claude effort list was a fixed table that offered `medium` to `xhigh` for Opus and only `medium` and `high` for every other model, so `low` and `max` never appeared. It now follows what `claude --effort` accepts for each model:

| Claude model | Effort levels |
|---|---|
| Aliases `opus`, `sonnet`, `fable`; Claude 4.7 and later | `low`, `medium`, `high`, `xhigh`, `max` |
| Opus 4.6, Sonnet 4.6 | `low`, `medium`, `high`, `max` |
| Opus 4.5 | `low`, `medium`, `high` |
| Earlier Claude 4 models: Haiku 4.5, Sonnet 4.5, Opus 4.1, Opus 4, Sonnet 4 | none; the effort selector is disabled |

The bare `Fable` name reported by Claude's per-model usage limits is now listed as the `fable` alias.

---

## 3. Model and effort lists redraw at once

After a provider or model was picked, the dashboard waited for focus to leave the selector and for the next 5-second poll before it redrew the dependent lists, which made the card feel slow. The lists now redraw immediately after each pick. Loading was never the cause: the page already holds the model catalogue and refreshes it only when **↻ Rescan** is pressed.

---

## 4. Remove aliases left by earlier versions

Leftover aliases sit in the `models` section of `~/.d3nexus/personas.json`, and in `<repo>/.agents/config/personas.json` for bindings saved with the **project** scope.

1. Back up each file you will edit.
2. For every entry in `models`, check whether its `cli` actually offers its `id`:
   - `gemini-*` ids belong to `agy` only.
   - `gpt-*` ids belong to `codex`; `agy` also lists `gpt-oss-*` models.
   - `opus`, `sonnet`, `fable` and `claude-<family>-<major>-<minor>` ids such as `claude-sonnet-5-5` belong to `claude`. `agy` lists Claude models only with an effort suffix or template (`claude-sonnet-5-5-{effort}`), plus a few literal ids such as `claude-sonnet-4-6`; `kiro` uses dotted ids such as `claude-opus-5.5`.
   - Outside `agy`, an `id` containing `{effort}` is never valid.

   An entry whose `cli` does not offer its `id` is a leftover. Most leftovers are named `<cli>-<other alias>`, optionally with a `-2`-style suffix, and carry the `id` of that other alias, or that id with `{effort}` filled in. If you are unsure about an entry, keep it.
3. Before deleting a leftover, search `presets`, `overrides` and `review.providers` in the global file and in every repository's project file for its alias name. If a persona override still uses it, rebind that persona in the card: open that repository's tab, set the card's scope to the file where you found the reference, and pick a model of the persona's provider. For a hit in `presets`, in a `fallback_model` or in `review.providers`, edit that entry to name a valid alias of the same provider. Deleting an alias that a preset or override still names makes the whole persona configuration invalid, and the card then shows **Persona configuration invalid**. A review provider that still names it does not fail validation; it passes the alias name to its CLI as a model id instead of the model the alias stood for.
4. Delete the leftover entries, either by editing the file or by running `python3 <kit>/scripts/dev_config.py models remove <alias> --scope global` (`--scope project` for a project file) inside a repository. The command refuses while that repository's configuration still uses the alias, but it does not check other repositories. Then reload the Tasks Dashboard.

---

## Verifications & Quality Gates Passed

- `bash scripts/verify.sh --full`: **198 active test suites PASS** in 157.11 s across 14 workers (`PASS — safe to publish`), including section 32 (`tests/test_tdp_model_discovery_and_bindings.py`, `tests/test_tasks_dashboard_pool_persona_e2e.py`).
- The dashboard, persona and model-discovery suites (49 files) passed with **825 tests**. The new tests failed before their fixes and passed after them.
- `@quality_check` (`--profile pr`): **GATE_VERDICT: PASS** (`agent-tools-python:lint`, `agent-tools-python:test`).
