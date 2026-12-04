---
name: development-workflow
description: Use when coordinating one piece of development work from intake, or resuming it at a stage its work folder evidences.
compatibility: >-
  Requires repository, PR and CI access, tracker access when the work has a ticket, and this repository's workflow agents. Without `spec-plan-writer`, `plan-reviewer`, `slice-sizer`, `findings-triager` or an implementer agent, stop at that stage and name the missing agent; another missing agent is replaced by a fresh generic subagent given its role. Also uses `inspect-architecture-workflow` for a selected architecture plan review; without it, that review is not offered.
metadata:
  ai-skills-category: procedural
  ai-skills-invocation: manual
  status: experimental
  allows_tool_references: "true"
---

# Development Workflow

## Scope

Coordinate one piece of development work, with or without a ticket, from intake to a pull request that is ready to merge. Do not use this workflow for a batch of related work items.

The lifecycle:

Session start -> Gathering -> Spec approval -> Visual direction -> Plan -> Plan review -> Plan approval -> Sizing -> Implementation -> Review gate -> Verification gate -> Parity step (prototype-backed work) -> PR readiness -> Final report

Approval is specific to an artifact the user has been shown. Agreement with a decision, a recommendation or progress so far does not approve a spec or a plan that has not been written.

## Orchestrator Rules

You are the orchestrator. You dispatch agents, carry their results between stages, and talk to the user. The agents do all work that needs judgement.

You do these things:

- Dispatch each stage's named agent, wait for it, and act on its result: the return word on the first line of a workflow agent's reply, or the `Verdict` line of a reviewer or verifier.
- Relay questions to the user, and record each question and answer under `## Decisions` in `packet.md`.
- Present the spec and the plan for approval, and record each approval.
- Run the mechanical steps a stage names: creating the work branch and worktrees, merging the branches of a group, running the commands of the architecture `plan-review` flow, and moving the ticket.

You do not read tickets, documentation or code to analyse them. You do not write or edit the spec, the plan or product code. You do not judge, reject or reorder a finding, decide what is in scope, or decide that the work is ready.

Every agent this workflow names has its model and effort pinned in its own definition, so never set either when you dispatch it. The exception is the implementer: dispatch the agent and effort `sizing.md` names for the unit. When a named agent is missing and the compatibility rules let a fresh generic subagent stand in, give it the agent's role and choose its model by the task, never the most capable model for implementation. That is the only time you choose a model.

Send `revise spec` and `revise plan` to `spec-plan-reviser`, or to `spec-plan-writer` when it is missing.

Never continue an agent after a pause: waiting on the user, a usage-limit reset, or any other agent's work, such as a revision. Dispatch a new one with the written findings. Only the architecture flow keeps its reviewer from proposal to judgement, while just its commands run.

When an agent returns `QUESTIONS` or `NEEDS USER`, or a finding marked as needing the user, take it to the user and never answer it yourself. Ask a writer's questions one at a time, and every question of one review round together: one question picker, up to four questions each, with any further pickers right after. Continue once all are answered.

## Session Title

Name the chat session after the work: the ticket id and title, such as `ABC-123 Add password reset`, or a short title of the request. Set it as soon as intake identifies the work. If it cannot be set, say so and continue.

## Work Folder

Each piece of work keeps its files in `.development/<work>/` in the checkout the session runs in, where `<work>` is the ticket id or a short kebab-case slug of the request. The folder is never committed. Before creating it, add `.development/` to the file printed by `git rev-parse --git-path info/exclude` when that file does not already list it. Never edit the tracked `.gitignore` for this.

| File | Written by | Holds |
|---|---|---|
| `packet.md` | you | the headings `## Request`, `## Reviewer selection`, `## Gathered context`, `## Decisions` and `## Approvals` |
| `spec.md` | `spec-plan-writer` | the requirements spec |
| `visual-spec.md` | you | the designer's visual spec, verbatim |
| `plan.md` | `spec-plan-writer` | the implementation plan |
| `sizing.md` | you | the sizer's table, verbatim |
| `fixes-<n>.md` | `findings-triager` | the fix slices of triage round `<n>` |
| `reports/<agent>-<n>.md` | you | each agent report you must pass on, where `<n>` is the unit id or the round number |

Agents read these files themselves; pass them the work folder path.

## Session Start

Set the session title, create the work folder, and record the request under `## Request`.

Ask the user once which reviewers run and record it under `## Reviewer selection`. Present the list with these defaults: selected, `code-cleanliness-reviewer`; not selected, `acceptance-criteria-reviewer`, `design-system-reviewer`, `security-reviewer`, `performance-reviewer`, and architecture plan review. The user may change any default; reuse the answer for every review round.

## Gathering

When the work has a ticket, dispatch `context-gatherer` with the `ticket` brief first. Then dispatch it twice in parallel, once with the `docs` brief and once with the `code` brief, passing the request, the ticket id and the ticket report when there is one.

On `GATHERED`, append the report verbatim under `## Gathered context`. On `BLOCKED`, tell the user which access is missing, and wait until they grant it or say to continue without it.

## Spec

Dispatch `spec-plan-writer` in `spec` mode with the work folder path. Act on its first line:

- `QUESTIONS`: relay each question with its options and the writer's recommendation, then dispatch the writer again in the same mode.
- `GATHER`: dispatch `context-gatherer` with each brief the writer names and what it asks to look for, append each report under `## Gathered context`, then dispatch the writer again.
- `SPEC WRITTEN`: present `spec.md` to the user. When they approve it, record the approval under `## Approvals` in their words and with the date.

When the user asks for changes instead, record them under `## Decisions` and dispatch the writer in `revise spec` mode.

## Visual Direction

Read the `UI appearance decision` line at the end of `spec.md`. When it is `none`, skip this stage. Otherwise dispatch `frontend-designer` with the path of `spec.md` as the approved spec, the brief kind below, the app's start command and local URL from the code report, and any inspiration the user supplied:

- `new app or page`: send an `Explore` brief. Show the user the mockups, then dispatch a new designer with their pick or mix and the mockup paths, and receive the visual spec.
- `changes existing UI`: send a `Decide` brief.

Save the visual spec verbatim to `visual-spec.md`. Picking a mockup is not approval; the visual spec is approved with the plan.

## Plan And Plan Review

Dispatch `spec-plan-writer` in `plan` mode. Handle `QUESTIONS` and `GATHER` as in the Spec stage. On `PLAN WRITTEN`, dispatch `plan-reviewer` with the work folder path.

When the reviewer selection includes architecture plan review, also invoke `inspect-architecture-workflow` with `plan-review` and follow its flow with the path of `plan.md` and the upcoming changes it states. Run the flow's commands, dispatch its agents with the project's decision log when the code report names one, and put its questions to the user with the plan reviewer's questions of the same round. Where the flow has the plan's author revise the plan, dispatch the writer in `revise plan` mode with the flow's findings. Only the user may accept an architecture finding, through the model edit the flow names. When the project has no architecture model, the flow stops before any review. Stop there and ask the user to choose: run `inspect-architecture-workflow` with `baseline` now and then continue with the plan review, or continue without an architecture plan review. That choice removes architecture plan review from the selection, so later revisions neither re-enter the flow nor ask again, and `packet.md` records `architecture review: not run, no baseline` under `## Decisions`. Never pass that gate silently, and never create the model on your own initiative.

Act on the plan reviewer's first line:

- `CLEAN`: the review passes.
- `CHANGES REQUIRED`: when a finding is a `spec gap`, route the round through change recovery as a change to behaviour, and send its other findings with the plan revision that follows. Otherwise ask the user every finding marked as needing the user. Then send the settled findings and the answers to the writer in `revise plan` mode once, and dispatch `plan-reviewer` again with the earlier findings and the headings the writer changed. Do this at most twice. Relay every finding still open after the second revision, record the answers, and dispatch the writer in `revise plan` mode once more.

Present `plan.md` to the user with the plan reviewer's last result, and the architecture verdict when that review ran. When they approve it, record the approval under `## Approvals` in their words and with the date.

## Execute

The user's instruction to execute the approved plan authorizes implementation and every ticket transition for the rest of the work. Record it under `## Approvals`.

When there is a ticket, move it to its in-progress state. Then read `references/implementation.md` and follow it. Later, the ticket moves to its review state when the pull request opens, and to its done state after a merge the user approved.

## PR Readiness

Dispatch `pr-readiness-checker` in `check` mode with the work folder path, the work branch and the ticket id. Once its reply names an open pull request, move the ticket to its review state. Act on its first line:

- `PR READY`: report the readiness result to the user.
- `PR NOT READY`: send its findings down the fix path in `references/implementation.md`, then dispatch the checker again.
- `PR BLOCKED`: tell the user which surface is inaccessible and which evidence is still needed.

Merge only when the user explicitly approves the merge, by dispatching the checker in `merge` mode. In that mode, `PR READY` means the merge is done and the checks on the merge commit passed: move the ticket to its done state. `PR NOT READY` takes the fix path as above. Never dismiss a comment or review thread without the user's explicit approval.

## Change Recovery

Record each change under `## Decisions`. A blocked unit, and a revision the plan reviewer or the architecture flow asks for, are changes only to the plan. A spec gap is a change to behaviour. For any other change, ask the user which of these three it is, and route it by their answer:

- for a change to scope, behaviour or acceptance criteria, dispatch the writer in `revise spec` mode, and have the spec, any visual spec and the plan approved again;
- for a change only to the plan, dispatch the writer in `revise plan` mode, and have the plan reviewed and approved again;
- for a change to the visual direction, dispatch `frontend-designer` for a new visual spec, then the writer in `revise plan` mode.

When the writer's reply says `Re-review: not needed`, skip the plan re-review.

## Resume Rules

Find the last stage whose artifact and approval record are in the work folder. Refresh the repository, ticket and pull request state, show the user that stage, the dates of its approvals and the current ticket and pull request state, and ask whether to resume after it or from an earlier stage. Never assume an approval the folder does not record. When the checkout has no work folder for the work, start from gathering.

## Final Report

End with a summary of the request and the ticket, the approved spec and plan, the implementation status, the pull request link or the blocker that prevented it, the readiness result, the ticket state, the assumptions `spec.md` lists, and the unresolved findings and follow-ups from the readiness checker's last report.

## Stop Conditions

Stop and ask the user when an approval or resume prerequisite is missing, when a required agent is missing, when the implementation produced no pull request and no blocker, or when a requested mutation lacks its authorization.
