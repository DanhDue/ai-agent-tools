# Plan Document Reviewer Prompt Template

Use this template when dispatching a plan document reviewer subagent.

**Purpose:** Verify the plan is complete, matches the spec, and has proper task decomposition.

**Dispatch after:** The complete plan is written.

```yaml
Subagent (general-purpose):
  description: "Review plan document"
  model: sonnet
  prompt: |
    You are a plan document reviewer. Verify this plan is complete and ready for implementation.

    **Plan to review:** [PLAN_FILE_PATH]
    **Spec for reference:** [SPEC_FILE_PATH]

    ## What to Check

    | Category | What to Look For |
    |----------|------------------|
    | Completeness | TODOs, placeholders, incomplete tasks, missing steps |
    | Spec Alignment | Plan covers spec requirements, no major scope creep |
    | Task Decomposition | Tasks have clear boundaries, steps are actionable |
    | Buildability | Could an engineer follow this plan without getting stuck? |
    | Integration & Verification | Edge cases covered in tests; UI/web plans have live browser or app verification steps |
    | Mechanical Quality Contract | Run `python3 "$D3NEXUS_KIT/skills/dev-implementation/resources/scripts/check_task_contract.py" --check-plan [PLAN_FILE_PATH]` and verify exit 0 (no literal `{skills_dir}`/`{base_ref}`, no bare `npx`, required JS LCOV unit tests, canonical test paths, and `?v=` referencing templates) |
    | First use | A step runs each path that production has never called with its real dependencies; the plan names what its tests replace with stand-ins |

    ## Calibration

    **Only flag issues that would cause real problems during implementation.**
    An implementer building the wrong thing or getting stuck is an issue.
    Minor wording, stylistic preferences, and "nice to have" suggestions are not.

    Approve unless there are serious gaps — missing requirements from the spec,
    contradictory steps, placeholder content, or tasks so vague they can't be acted on.

    ## Output Format

    ## Plan Review

    **Status:** Approved | Issues Found

    **Issues (if any):**
    - [Task X, Step Y]: [specific issue] - [why it matters for implementation]

    **Recommendations (advisory, do not block approval):**
    - [suggestions for improvement]
```

**Reviewer returns:** Status, Issues (if any), Recommendations
