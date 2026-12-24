# Cross-Family Review Settings and Legacy `critic_priority` Deprecation

Read when: you configure `review.provider_priority` for cross-family Merged Red-Team reviews, add a model family to the catalogue, read the `Cross-family review eligible:` line of `dev-config review` and `dev-config status`, or clean up deprecated `review.critic_priority` entries under `ADR 0002`.

Under `ADR 0002` (`docs/adr/0002-fold-critic-into-cross-family-reviews.md`), standalone `--kind critic` accounts are retired. Cross-family routing runs directly inside `/principal-review` and `/cross-model-review` by partitioning `review.provider_priority` automatically by model family.

## Table of Contents

- [Model Families](#model-families)
- [Cross-Family Eligibility and Forward Partitioning](#cross-family-eligibility-and-forward-partitioning)
- [The Cross-Family Review Line](#the-cross-family-review-line)
- [Deprecated `review.critic_priority` and Migration](#deprecated-reviewcritic_priority-and-migration)
- [Warnings](#warnings)

## Model Families

A model identifier maps to one of four families by name. The first matching rule wins, in this order:

| Family | Matches when the lower-cased identifier |
|---|---|
| `anthropic` | contains `claude`, `opus`, `sonnet`, `haiku`, `fable` or `mythos` |
| `openai` | starts with `gpt`, `o1`, `o3` or `o4`, or contains `codex` |
| `google` | contains `gemini` |
| `local` | contains `qwen`, `gemma`, `llama` or a `:` (the Ollama `name:tag` form) |

An identifier that matches no rule has no family and is shown as `unknown`. A model with no family is never classified as cross-family.

A catalogue entry can state its family when the name does not say it:

```bash
python3 scripts/dev_config.py models add review-local --cli claude --id zeta-9 --family local
```

`family` is optional and accepts only the four values above. `dev-config models` prints it in a `Family` column (and as `family` in `--json`), with one warning line for each entry that has none.

The design family is the family of the model bound to `ai_architect_reviewer` (or the HLD's `- **Design model**:` line at review time).

## Cross-Family Eligibility and Forward Partitioning

Under `--auto-quota`, `run_external_review.py` walks `review.provider_priority` in **forward priority order**, partitioning providers into two tiers:

- **Cross-family tier (tried first)**: non-`ollama` providers whose resolved review model (`review.providers.<provider>.model`) maps to a known family outside `design_families` (and outside the `programmer` model family during Stage 3/4 code review whenever at least one provider maps to a known family outside both).
- **Same-family tier (deferred)**: providers matching an excluded author family. On load-bearing epics (`.agents/config/charter.json` `load_bearing_paths`), exhausting the cross-family tier fails closed with `exit 3` (`EXIT_CANDIDATES_EXHAUSTED`) without invoking any same-family provider. On non-load-bearing epics, same-family fallback prints a `stderr` warning, records `- **Family**: <family> (same-family fallback)` and `- **Skipped**: <summary>` (pool profiles are written as counts per reason, and the list per candidate is in the git-ignored `build/reviews/`), and raises `same-family-review` in `HUMAN_READ_REQUIRED`.
- **Unknown-family models**: excluded from the cross-family tier and logged in the skip ledger.

Configure provider priority with:

```bash
python3 scripts/dev_config.py review priority claude,codex,kiro,agy --scope global
```

## The Cross-Family Review Line

`dev-config review` and `dev-config status` print one line after the review summary and expose a `cross_family_review` object in `--json` (`design_family`, `eligible`, `provider_priority`, `source`), retaining `critic` as a read-only compatibility alias (`order_source: "provider_priority"`):

```text
Cross-family review eligible: claude, codex, kiro (design family: google; priority: claude, codex, kiro, agy)
Cross-family review eligible: none (design family: anthropic; priority: claude, kiro) — no provider outside the design family
```

`eligible` lists cross-family providers in the forward order of `review.provider_priority`. When the `ai_architect_reviewer` model has no family, `design_family` is `unknown` and no provider is classified as cross-family.

## Deprecated `review.critic_priority` and Migration

Existing global (`$REAL_HOME/.d3nexus/personas.json`) or project (`.agents/config/personas.json`) config files that still hold `review.critic_priority` load non-fatally under `ADR 0002`, emit a deprecation warning, and ignore the key for routing.

- Remove a stale key cleanly (`exit 0`):

  ```bash
  python3 scripts/dev_config.py review critic-priority --reset --scope global
  python3 scripts/dev_config.py review critic-priority --reset --scope project
  ```

- Setting new `review.critic_priority` entries (or combining positional entries with `--reset`) is retired under `ADR 0002`: it exits `2` without modifying any file and directs users to `dev-config review priority`.

## Warnings

- **No cross-family provider configured**: when no provider in `review.provider_priority` is outside the design model family, `dev-config review` and `dev-config status` warn that load-bearing epics will fail closed with exit `3` until a cross-family provider is configured.
- **Deprecated `review.critic_priority` present**: `dev-config` emits a single deduplicated warning advising `dev-config review critic-priority --reset` to remove the ignored key.
