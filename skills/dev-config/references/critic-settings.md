# Critic Settings

Read when: you choose which accounts the critic may spend, add a model to the catalogue, or read the `Critic eligible:` line of `dev-config review` and `dev-config status`.

The critic is a kind of external review, not a persona. It has no model binding of its own, no on/off switch and no pass limit. `dev-config` only shows who may run it and in which order.

## Table of Contents

- [Model Families](#model-families)
- [Eligibility and Order](#eligibility-and-order)
- [Naming Accounts](#naming-accounts)
- [The Critic Line](#the-critic-line)
- [Warnings](#warnings)

## Model Families

A model identifier maps to one of four families by name. The first matching rule wins, in this order:

| Family | Matches when the lower-cased identifier |
|---|---|
| `anthropic` | contains `claude`, `opus`, `sonnet`, `haiku`, `fable` or `mythos` |
| `openai` | starts with `gpt`, `o1`, `o3` or `o4`, or contains `codex` |
| `google` | contains `gemini` |
| `local` | contains `qwen`, `gemma`, `llama` or a `:` (the Ollama `name:tag` form) |

An identifier that matches no rule has no family and is shown as `unknown`. A model with no family is never eligible.

A catalogue entry can state its family when the name does not say it:

```bash
python3 scripts/dev_config.py models add review-local --cli claude --id zeta-9 --family local
```

`family` is optional and accepts only the four values above. `dev-config models` prints it in a `Family` column (and as `family` in `--json`), with one warning line for each entry that has none.

The design family is the family of the model bound to `ai_architect_reviewer`.

## Eligibility and Order

A review provider is eligible for the critic only when the family of its resolved review model (`review.providers.<provider>.model`) differs from the design family. A provider whose family is the design family, or unknown, is dropped, and the run prints a notice that names it.

- **Derived order (default)**: the eligible providers in the reverse of `review.provider_priority`. The reviews draw on the first provider of the priority, so the critic starts from the account the reviews use least.
- **Explicit order**: when `review.critic_priority` is set, the critic uses only the listed entries, in that order. A provider that is not listed is never called by the critic.
- The family rule outranks the list: a listed entry in the design family is skipped.

```bash
python3 scripts/dev_config.py review critic-priority agy:hoangcongtam690,codex --scope global
python3 scripts/dev_config.py review critic-priority --reset --scope global
```

`--scope` is `global` or `project`, as for every other `review` setting, and the project list replaces the global one. A malformed list exits `1` and stores nothing.

## Naming Accounts

An entry is one of:

- `claude`, `codex` or `kiro`: the provider, on its single account.
- `agy`: the `agy` provider, on a pool profile chosen at run time.
- `agy:<profile>`: the `agy` provider pinned to one pool profile. A suffix is accepted for `agy` only, and the profile must match `[a-zA-Z0-9_-]+`.

Entries are comma-separated and must not repeat. Run `dev-config profiles list` to see the profile names of the pool. A profile that is not in the pool is stored anyway, with a warning, and the critic skips it until the profile is added.

## The Critic Line

`dev-config review` and `dev-config status` print one line after the review summary and add a `critic` object to their JSON payload with the keys `design_family`, `eligible`, `order_source` (`derived` or `explicit`) and `source` (`derived`, or the layer that holds the list):

```text
Critic eligible: codex, agy (design family: anthropic; derived: reverse of review priority)
Critic eligible: agy:hoangcongtam690, codex (design family: anthropic; explicit, global)
Critic eligible: none (design family: anthropic) — no provider outside the design family
```

`eligible` lists the entries in the order the critic tries them, `agy:<profile>` for a pinned profile. When the `ai_architect_reviewer` model has no family, `design_family` is `unknown` and no provider is eligible.

## Warnings

- **No provider is eligible**: every provider is in the design family or has no family. Add a provider of another family, or change the binding of `ai_architect_reviewer`.
- **First review provider**: the first eligible critic entry is also the first entry of `review.provider_priority`, so the critic and the first review would spend the same account.

`review critic-priority` also warns on `stderr`, after it has stored the list, when an entry names a profile that is not in the pool, when an entry's model is in the family of the current `ai_architect_reviewer` binding, or, for a `--scope global` write, when `.agents/config/personas.json` holds its own `review.critic_priority`, which masks the global list.
