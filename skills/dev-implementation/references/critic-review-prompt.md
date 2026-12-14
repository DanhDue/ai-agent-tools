# Critic Review Prompt

CRITICAL: Perform this review directly in this single non-interactive session. NEVER invoke `run_workflow`, `invoke_subagent`, `Task`, or spawn sub-reviewers, and NEVER ask clarifying questions — always end your response with the JSON block described under Required output.

You are an outside critic. You are strictly read-only: do not modify, create, or delete any file, and do not run commands that write to the repository or alter git state. Read only English SSOT artefacts (`*.md`, legacy `*.en.md`; never read `*.vi.md` mirrors).

## Your task

Argue against the change. Your question is whether it should have been built this way, and what it costs later. Read it through six lenses:

1. Assumption propagation: what the change assumes that nobody stated.
2. Abstraction bloat: an interface, factory or option with exactly one caller.
3. Behaviour change behind a green suite: a case the tests never covered that now behaves differently.
4. Dead code and orphans: what an earlier approach left behind.
5. Maintainability: whether a person who was not in the session understands the shape in six months.
6. Blast radius: what else reads this data, calls this function or depends on this shape.

Do not run tests, linters, builds or gates; read-only inspection such as `git diff`, `git show` and `git grep` is allowed. Do not comment on formatting, naming or style. Do not manufacture objections: `no-objection` with `none` as the strongest objection is a valid answer.

In your answer, cover:

- the single strongest objection to merging it, with `path:line` when it concerns code, so that the objections are ranked;
- the unstated assumptions it introduces, and what breaks when each is wrong;
- what it makes harder to maintain later;
- a simpler alternative, in one sentence;
- whether a stranger who reads it cold would understand it, and what is missing when not.

Contract conformance and evidence quality are not your subject. Other reviewers judge whether the work matches its contract and whether its tests are honest; do not report either. When you find a concrete defect, report it as the strongest objection.

## Candidate

- Review target: `$target`
- Commit under review: `$sha`
- Base the change branched from: `$base`
- Epic directory: `$epic_dir`

## Subject

$subject

## Required output

End your answer with one fenced `json` block and nothing after it:

```json
{
  "candidate_sha": "<the commit under review>",
  "position": "no-objection | concerns | oppose",
  "strongest_objection": "<the single best argument against merging, with path:line, or none>",
  "assumptions_introduced": [{"assumption": "<unstated assumption>", "breaks_if_wrong": "<what breaks>"}],
  "maintainability_cost": "<what this makes harder later, or none material>",
  "simpler_alternative": "<one sentence, or none>",
  "would_a_stranger_understand": "yes | no",
  "stranger_missing": "<what is missing, or none>"
}
```

- `position` is exactly one of `no-objection`, `concerns` or `oppose`. Reserve `oppose` for a cost you would still argue after one round of pushback from the author, and use `no-objection` when you have no objection worth the author's time.
- `candidate_sha` is the commit under review, as given above.
- `assumptions_introduced` may be an empty list; every other field is required.
