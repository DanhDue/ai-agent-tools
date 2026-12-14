# Spec Risk Sections

Read when: you write the `## Non-Goals` and `## Shipped Announcement` sections of a spec, or
`check_document.py --require-spec-sections` reports one of them. The flag is described in
[`check_document.py`](../../doc_quality_check/resources/scripts/check_document.py); the skill that
requires it is [`dev-brainstorming`](../SKILL.md).

## What each section holds

- **`## Non-Goals`**: at least one item the work deliberately does not do. This is where an idea is
  cut while that is still cheap.
- **`## Shipped Announcement`**: two to five sentences written as if the change had already
  shipped, for the person it affects.

## Plain-prose rule for the announcement

The announcement names no file, function or command, and holds no code span and no fenced block. A
code span there is a sign the spec describes an implementation, not an outcome. If the announcement
cannot be written without one, the value to that person is unclear: go back to the design. The flag
checks for code spans and fenced blocks only; it does not count sentences.

## Examples

A `## Non-Goals` section:

```markdown
## Non-Goals

- No billing changes: invoices keep their current format.
```

A `## Shipped Announcement` section:

```markdown
## Shipped Announcement

Refunds now arrive the same day. You no longer wait three business days to see the money back.
```

## Messages

Each finding is printed on its own line, ending with its message; Non-Goals findings come before
announcement findings.

| Message | Condition |
|---------|-----------|
| `missing section "## Non-Goals"` | No line equals the heading, ignoring trailing whitespace. |
| `missing section "## Shipped Announcement"` | Likewise. A missing section produces only this finding. |
| `section "## <name>" is empty` | The section has no non-blank line before the next `##` heading or the end of the file. |
| `"## Shipped Announcement" must not contain code spans or fenced blocks` | The announcement body holds a backtick character or a fence line. |

A section body runs to the next level-two heading, so `###` headings belong to it. Headings inside
fenced blocks are ignored.
