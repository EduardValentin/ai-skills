---
name: development-workflow
description: Use when coordinating one piece of development work from intake, or resuming it at a stage its work folder evidences.
compatibility: >-
  Requires the superpowers plugin, which the writer follows for design and plan, the session for execution; without it, stop at session start. Needs repository, PR, CI and tracker access, Python 3 and the workflow agents. Without `spec-plan-writer` or `plan-reviewer`, stop at that stage; a generic subagent given its role replaces any other. Architecture plan review needs `inspect-architecture-workflow`. Without `hooks/agent_resume_guard.py`, only the writer is continued.
metadata:
  ai-skills-category: procedural
  ai-skills-invocation: manual
  status: experimental
  allows_tool_references: "true"
---

# Development Workflow

## Scope

Coordinate one piece of development work, with or without a ticket, from intake to a finished branch, usually a pull request that is ready to merge. Do not use this workflow for a batch of related work items.

The lifecycle:

Session start -> Gathering -> Spec approval -> Visual direction -> Plan -> Plan review -> Plan approval -> Implementation and its whole-branch review with the selected reviewers -> Verification and the parity step -> Finishing the branch -> PR readiness -> Final report

When verification begins, read `references/after-implementation.md`.

Only a plan the user has been shown can be approved: agreement with a decision, a recommendation or progress so far does not approve an unwritten plan.

## Session Rules

Up to plan approval, each stage is done by the agent it names, and you never write or edit the spec or plan. Act on each agent's result: a workflow agent's first-line return word, or a reviewer's or verifier's `Verdict` line. Give every agent that returns a report the path for it under `reports/`, and read a report only when you are about to rule on it.

Up to plan approval, when an agent returns `QUESTIONS`, or a finding marked as needing the user, take it to the user and never answer it yourself; after plan approval, it goes to the adviser. Ask every question of one review round together, in question pickers of up to four questions each shown one after another, continuing once all are answered. Record each question and answer under `## Decisions` in `packet.md`, and each approval, in the user's words and dated, under `## Approvals`.

Send `revise spec` and `revise plan` to the writer by continuing it, with the paths of the spec and, once written, the plan. Every dispatch of the writer and `plan-reviewer` carries the worktree path from `## Base`, where the spec and the plan are written.

When a continuation is refused or fails, read `references/replacing-an-agent.md` and dispatch a new agent as it says; when no hook in your settings runs `agent_resume_guard.py`, do that instead of continuing any agent but the writer.

## Work Folder

Each piece of work keeps its files, never committed, in `.development/<work>/` in the session's checkout, where `<work>` is the ticket id or a short kebab-case slug of the request. Before creating it, add `.development/` to the file `git rev-parse --git-path info/exclude` prints when it is not listed, rather than editing the tracked `.gitignore`.

| File | Holds |
|---|---|
| `packet.md` | the headings `## Request`, `## Base`, `## Review selection`, `## Gathered context`, `## Decisions`, `## Approvals` and `## Artifacts`; the gathered context and the artifacts are recorded by path |
| `visual-spec.md` | the visual spec, written by the designer |
| `writer-notes.md`, `designer-notes.md` | the writer's and the designer's handoff notes |
| `reports/<agent>-<n>.md` | each agent's report, written by the agent, where `<n>` counts that agent's reports |
| `reports/implementation-decisions.md` | the rulings, in the format Execute gives, and the findings left open |

For the work folder, the spec and the plan, always give absolute paths in the checkout that holds them, even when an agent works in a worktree.

## Session Start

First check that the superpowers plugin's skills are available; if not, stop and say so. Name the chat session by the ticket id and title, or a short request title, once known, and say so if that fails. Create the work folder in the session's starting checkout and record the request under `## Request`.

Before gathering, fetch the remote and set up an isolated workspace with `superpowers:using-git-worktrees` on the default branch or the branch the user names; starting this workflow is the user's consent; do not ask. Record the base ref, commit and worktree path under `## Base`.

When the owner's first message says the finished branch should become a pull request, or be kept as it is, record `Integration: pull request` or `Integration: keep the branch` under `## Base`; otherwise, including a wish to merge, record `Integration: not stated`. Do not ask.

## Gathering

When the work has a ticket, dispatch `context-gatherer` with the `ticket` brief first. Then dispatch it twice in parallel, with the `docs` and `code` briefs, passing the request, the ticket id and any ticket report. Every `docs` and `code` brief carries the worktree path and base from `## Base`.

On `GATHERED`, record the report's path under `## Gathered context`, with the values a `code` hand-back gives. On `BLOCKED`, tell the user which access is missing, and wait until they grant it or say to continue without it.

## Spec

Dispatch `spec-plan-writer` in `spec` mode with the work folder path. Act on its first line:

- `QUESTIONS`: show the user the writer's message as written, and continue the writer with their answer.
- `GATHER`: dispatch `context-gatherer` with each brief the writer names and what it asks to look for, record each report's path under `## Gathered context`, then continue the writer.
- `SPEC WRITTEN`: record its path under `## Artifacts`. With `Approved in conversation: yes`, the quoted words are the spec approval. With `no`, present the spec with its `Reviews` line; the reply approves the spec and settles the reviews, and a review it strikes or adds goes back to the writer to rewrite that line, and its next `SPEC WRITTEN` needs no new approval. On either branch, once the spec is approved, copy its final `Reviews` line under `## Review selection` and continue.

When the user asks for changes instead, record them under `## Decisions` and send a `revise spec`.

Without `inspect-architecture-workflow`, strike architecture plan review from every review list you show or copy.

## Visual Direction

When the `UI appearance decision` line at the end of the spec is `none`, skip this stage. Otherwise dispatch `frontend-designer` with the spec's path, the paths of `visual-spec.md` and `designer-notes.md`, the brief below, the app's start command and local URL from the `code` hand-back, and any inspiration the user supplied:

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

## Execute

Plan approval authorizes implementation and every later ticket transition; the recorded `Integration:` line or the owner's answer to the finishing menu authorizes integration. Move any ticket to its in-progress state.

After plan approval, no ruling waits for the owner but the merge, a stop the approved plan names, an adviser's `FOR THE OWNER` question, and anything hard to undo: a data model or migration, an API contract used outside the repository, deleting production user data, or anything that stops plan execution on its own, which is an irreversible or destructive operation, a security-sensitive action, or a side effect outside the worktree that the owner has not authorized. Rule yourself when the ruling can be carried out without contradicting or adding to the spec or the plan. When it cannot, when two reviewers disagree, or when something promised would be deferred or dropped, including a conflict from the scan before the first task whose resolution would change the plan, dispatch a fresh `decision-adviser` with the paths of `packet.md`, the spec, the plan, the reports the questions come from, the repository instructions and any decision log the `code` hand-back names, and the questions with their ids. Act on each question line it returns: on `PLAN STANDS`, proceed as it says; on `REVISE PLAN`, route its change through Change Recovery; on `FOR THE OWNER`, ask the owner. Record each ruling as `Ruling: <what was decided> — <why> — <what it costs if wrong> — by <coordinator | adviser>`.

Before you start, add to your task list, in this order: dispatching the selected reviewers with the whole-branch review, saving the records, holding back finishing, reading `references/after-implementation.md`, and then the verification round, finishing the branch, PR readiness and the final report. Then execute the plan at the path `## Artifacts` records, with the approach recorded at approval.

Dispatch the agent of every selected review, `design-system-reviewer`, `security-reviewer` or `performance-reviewer`, in parallel with the plan's whole-branch review, with its diff, the spec and plan paths and the repository instructions; their findings join that review's list, fixed with it under the same rules; with none selected, nothing is added. The spec holds the acceptance criteria and the expected-demand profile.

Once that review is clean, before the plan's workspace is deleted, save every ruling and every deferred or parked finding from the plan's progress ledger to `reports/implementation-decisions.md`, writing the file even when there is nothing to save, and append every later ruling to it.

When plan execution then says to use `superpowers:finishing-a-development-branch`, do not use it yet: instead, read `references/after-implementation.md` and follow it, and finish only from its Finishing The Branch stage.

Run a plan task headed `Coordinator checkpoint: <name>` yourself: dispatch the agent it names with the inputs and report path it lists, have its findings fixed as the plan's execution approach fixes its final review's findings, then rechecked once by a fresh agent of that kind, told it is a recheck, with the earlier report, the fix's commit range and the files that report names; stop for the owner only when the task says to.

## Change Recovery

Record each change under `## Decisions`. A revision the plan reviewer, the architecture flow or the adviser asks for is a change only to the plan; one the adviser asks for is reviewed again, approved again only when it is hard to undo, and recorded as a ruling in the plan's progress ledger while plan execution runs. A spec gap is a change to behaviour. For a change the user raises, ask them which of the three below it is, and route it by their answer:

- for a change to scope, behaviour or acceptance criteria, send a `revise spec`, and have the spec, any visual spec and the plan approved again;
- for a change only to the plan, send a `revise plan`, and have the plan reviewed and approved again;
- for a change to the visual direction, dispatch `frontend-designer` for a new visual spec, with `designer-notes.md`, then send a `revise plan`.

When the writer's reply says `Re-review: not needed`, skip the plan re-review.

## Resume Rules

Find the last stage from the approvals and artifact paths `packet.md` records and the reports under `reports/`, and refresh the repository, ticket and pull request state. Show the user that stage, its approval dates and the refreshed state, and ask whether to resume after it or from an earlier stage. Never assume an approval the folder does not record. Without a work folder, start from session start.

When `reports/implementation-decisions.md` exists, implementation is finished: never re-enter plan execution. Find the stage from the verification round's reports, written after implementation, and whether a pull request exists; without them, the verification round has not run.

When you resume at verification or a later stage, read `references/after-implementation.md` before acting.

## Stop Conditions

Stop and ask the user when an approval or resume prerequisite is missing, when the work reaches anything hard to undo that Execute lists, or a stop the approved plan names, when a required agent is missing, when the work ends with no pull request, no blocker and no owner's choice to keep or merge the branch, or when a requested mutation lacks its authorization.
