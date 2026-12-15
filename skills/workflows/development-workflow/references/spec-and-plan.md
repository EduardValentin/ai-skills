# Spec And Plan

The stages from the spec to the plan's approval: read this file when Gathering is done, then continue with Execute in `SKILL.md`. Session Rules, Work Folder, Change Recovery and Stop Conditions in `SKILL.md` still apply.

## Spec

Dispatch `spec-plan-writer` in `spec` mode with the work folder path. Act on its first line:

- `QUESTIONS`: show the user the writer's message as written, and continue the writer with their answer.
- `GATHER`: dispatch `context-gatherer` with each brief the writer names and what it asks to look for, record each report's path under `## Gathered context`, then continue the writer.
- `SPEC WRITTEN`: record its path under `## Artifacts`. With `Approved in conversation: yes`, the quoted words are the spec approval. With `no`, present the spec with its `Reviewers` line; the reply approves the spec and settles the reviewers, and a reviewer it strikes or adds goes back to the writer to rewrite that line, and its next `SPEC WRITTEN` needs no new approval. On either branch, once the spec is approved, copy its final `Reviewers` line under `## Reviewer selection` and continue.

When the user asks for changes instead, record them under `## Decisions` and send a `revise spec`.

Without `inspect-architecture-workflow`, strike architecture plan review from every reviewer list you show or copy.

## Visual Direction

When the `UI appearance decision` line at the end of the spec is `none`, skip this stage. Otherwise dispatch `frontend-designer` with the spec's path, the path of `visual-spec.md`, the brief below, the app's start command and local URL from the `code` hand-back, and any inspiration the user supplied:

- `new app or page`: send an `Explore` brief, show the user the mockups, and send their pick or mix back for the visual spec.
- `changes existing UI`: send a `Decide` brief.

Picking a mockup is not approval; the visual spec is approved with the plan.

## Plan And Plan Review

Continue the writer in `plan` mode with the spec's path and the instruction that each task ends by running the checks the repository's instructions name. On `QUESTIONS`, relay each question with its evidence, options and the writer's recommendation, then continue the writer. Handle `GATHER` as in the Spec stage. On `PLAN WRITTEN`, record its path and its `Recommended execution` line under `## Artifacts`, then dispatch `plan-reviewer` with the work folder path and the spec and plan paths.

When architecture plan review is selected, invoke `inspect-architecture-workflow` with `plan-review` and follow its flow with the plan's path and the upcoming changes the spec or plan states. Ask its questions with the plan reviewer's of the same round. The findings the flow gives the plan's author join the plan reviewer's in one `revise plan`, counting toward the same two revisions. Record its `Classification disputes` under `## Decisions` for the final report as architecture model disputes; they never hold the plan. Give its agents the project's decision log when the `code` hand-back names one. Only the user may accept an architecture finding, through the model edit the flow names. When the project has no architecture model, the flow stops before any review; ask whether to run `inspect-architecture-workflow` with `baseline` and then the plan review, or to continue without it. Continuing without it removes architecture plan review from the selection, so later revisions neither re-enter the flow nor ask again; record `architecture review: not run, no baseline` under `## Decisions`. Never pass that gate silently or create the model unprompted.

Act on the plan reviewer's first line:

- `CLEAN`: the review passes.
- `CHANGES REQUIRED`: a `spec gap` finding goes through change recovery, with the round's other findings in the next plan revision. Otherwise ask the user every finding marked as needing the user, send the report's path and the answers in one `revise plan`, and dispatch `plan-reviewer` again with that path and the headings the revision changed. After two such revisions, relay every finding still open, record the answers, and send one last `revise plan`.

Present the plan for approval with the plan reviewer's last result, the architecture verdict when it ran, and the recorded `Recommended execution` line. Approval accepts that approach unless the user names the other, and is the instruction to execute, with no separate stop; record the approach under `## Approvals`.
