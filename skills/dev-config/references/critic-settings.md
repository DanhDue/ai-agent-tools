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
- **Same-family tier (deferred)**: providers matching an excluded author family. When the cross-family tier is exhausted, `--auto-quota` falls back to this tier with a `stderr` warning, also on a load-bearing epic (`.agents/config/charter.json` `load_bearing_paths`), which only `--strict-cross-family` stops with exit `3` (`EXIT_CANDIDATES_EXHAUSTED`) instead. The fallback records `- **Family**: <family> (same-family fallback)` and `- **Skipped**: <summary>` (pool profiles are written as counts per reason, and the list per candidate is in the git-ignored `build/reviews/`), and raises `same-family-review` in `HUMAN_READ_REQUIRED`.
- **Unknown-family models**: excluded from the cross-family tier and logged in the skip ledger.

Configure provider priority with:

```bash
python3 scripts/dev_config.py review priority claude,codex,kiro,agy --scope global
```

## The Cross-Family Review Line

`dev-config review` and `dev-config status` print one line after the review summary and expose a `cross_family_review` object in `--json` (`design_family`, `eligible`, `provider_priority`, `source`), retaining `critic` as a read-only compatibility alias (`order_source: "provider_priority"`). Without `--epic`, `review` also says that the design family comes from the architect binding. With `--epic <epic_dir>` it reads the `Design model` of the epic's HLD (else the architect binding) and lists each excluded family with its source (`--json` adds `design_family_source`, `excluded_families` and `code_review`):

```text
$ dev-config review
Cross-family review eligible: claude, codex, kiro (design family: google; priority: claude, codex, kiro, agy)
design family from the architect binding; use --epic <epic_dir> for an epic

$ dev-config review --epic <epic_dir>
Cross-family review eligible: codex, agy (design family: anthropic; priority: claude, codex, kiro, agy)
Excluded families: anthropic (HLD Design model claude-opus-5-6)
Code review: excluded families: anthropic (HLD Design model claude-opus-5-6), google (programmer binding gemini-4-hydrogen-xhigh); eligible: codex

# with the priority claude,kiro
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

- **No cross-family provider configured**: when the design model family is known and no provider in `review.provider_priority` is known to be outside it, `dev-config review` and `dev-config status` warn that a load-bearing epic falls back to a same-family reviewer with a warning, and that `--strict-cross-family` makes it stop with exit `3` instead. When no provider of the priority has a known family, they warn instead that `--auto-quota` finds no reviewer and stops with exit `3`.
- **Deprecated `review.critic_priority` present**: `dev-config` emits a single deduplicated warning advising `dev-config review critic-priority --reset` to remove the ignored key.
