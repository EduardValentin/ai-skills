---
name: development-workflow
description: Use when coordinating one piece of development work from intake, or resuming it at a stage its work folder evidences.
compatibility: >-
  Requires the superpowers plugin, which the writer follows for design and plan, the session for execution; without it, stop at session start. Needs repository, PR, CI and tracker access, Python 3 and the workflow agents. Without `spec-plan-writer`, stop at that stage; a generic subagent given its role replaces any other. Without `hooks/agent_resume_guard.py`, only the writer is continued.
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

Session start -> Gathering -> Spec approval -> Visual direction -> Plan -> Plan approval -> Implementation and its whole-branch review with the selected reviewers -> Verification -> Finishing the branch -> PR readiness -> Final report

When verification begins, read `references/after-implementation.md`.

Only a plan the user has been shown can be approved: agreement with a decision, a recommendation or progress so far does not approve an unwritten plan.

## Session Rules

These rules cover the agents this workflow names. During plan execution, superpowers decides how its own implementers and reviewers are dispatched, answered and continued, and where they report.

Up to plan approval, each stage is done by the agent it names, and you never write or edit the spec or plan. Act on each agent's result: a workflow agent's first-line return word, or a reviewer's or verifier's `Verdict` line. Give every agent that returns a report the path for it under `reports/`, and read a report only when you are about to rule on it.

When an agent returns `QUESTIONS`, or a finding marked as needing the user, take it to the user and never answer it yourself. Ask every question of one agent's reply together, in question pickers of up to four questions each shown one after another, continuing once all are answered. Record each question and answer under `## Decisions` in `packet.md`, and each approval, in the user's words and dated, under `## Approvals`.

Every dispatch of the writer carries the worktree path from `## Base`, where the spec and the plan are written.

When a continuation is refused or fails, read `references/replacing-an-agent.md` and dispatch a new agent as it says; when no hook in your settings runs `agent_resume_guard.py`, do that instead of continuing any agent but the writer.

## Work Folder

Each piece of work keeps its files, never committed, in `.development/<work>/` in the session's checkout, where `<work>` is the ticket id or a short kebab-case slug of the request. Before creating it, add `.development/` to the file `git rev-parse --git-path info/exclude` prints when it is not listed, rather than editing the tracked `.gitignore`.

| File | Holds |
|---|---|
| `packet.md` | the headings `## Request`, `## Base`, `## Review selection`, `## Gathered context`, `## Decisions`, `## Approvals` and `## Artifacts`; the gathered context and the artifacts are recorded by path |
| `visual-spec.md`, `mocks/` | the designer's visual spec and mocks |
| `writer-notes.md` | the writer's handoff notes |
| `reports/<agent>-<n>.md` | each agent's report, written by the agent, where `<n>` counts that agent's reports |
| `reports/implementation-decisions.md` | the rulings and the findings left open |

For the work folder, the spec and the plan, always give absolute paths in the checkout that holds them, even when an agent works in a worktree.

## Session Start

First check that the superpowers plugin's skills are available; if not, stop and say so. Name the chat session by the ticket id and title, or a short request title, once known, and say so if that fails. Create the work folder in the session's starting checkout and record the request under `## Request`.

Before gathering, fetch the remote and set up an isolated workspace with `superpowers:using-git-worktrees` on the default branch or the branch the user names; starting this workflow is the user's consent; do not ask. Record the base ref, commit and worktree path under `## Base`.

When the owner's first message says the finished branch should become a pull request, or be kept as it is, record `Integration: pull request` or `Integration: keep the branch` under `## Base`; otherwise, including a wish to merge, record `Integration: not stated`. Do not ask.

## Gathering

When the work has a ticket, dispatch `context-gatherer` with the `ticket` brief first. Then dispatch it twice in parallel, with the `docs` and `code` briefs, passing the request, the ticket id and any ticket report. Every brief but `ticket` carries the worktree path and base from `## Base`.

On `GATHERED`, record the report's path under `## Gathered context`, with the values a `code` hand-back gives. On `BLOCKED`, tell the user which access is missing, and wait until they grant it or say to continue without it.

## Spec

Dispatch `spec-plan-writer` in `spec` mode with the work folder path. Act on its first line:

- `QUESTIONS`: show the user the writer's message as written, and continue the writer with their answer.
- `GATHER`: dispatch `context-gatherer` with each brief the writer names and what it asks to look for, record each report's path under `## Gathered context`, then continue the writer.
- `SPEC WRITTEN`: record its path under `## Artifacts`. With `Approved in conversation: yes`, the quoted words are the spec approval. With `no`, present the spec and take an approving reply as its approval. Once the spec is approved, show the two reviews of its `Reviews` line in one multi-select question picker, marking each one the writer turned on as `(Recommended)` and giving the writer's reason, and record the owner's selection under `## Review selection`.

When the user asks for changes to the spec or the plan they are shown, record them under `## Decisions` and continue the writer with their words.

## Visual Direction

When the spec's `UI appearance decision` line is `none`, skip this stage. Otherwise dispatch `context-gatherer` with the `design` brief, then `frontend-designer` with the spec's path, that report's path, the paths of `visual-spec.md` and `mocks/`, the app's start command and local URL from the `code` hand-back, and any inspiration the user supplied. Act on its first line:

- `MOCKS`: show the user the mocks, and continue the designer with their pick or their reasons for rejecting all three.
- `BLOCKED`: tell the user what the designer could not see, and wait.
- `VISUAL SPEC WRITTEN`: record its path under `## Artifacts`; nobody approves it.

## Plan

Continue the writer in `plan` mode with the spec's path and the instruction that each task ends by running the checks the repository's instructions name. On `QUESTIONS`, relay each question with its evidence, options and the writer's recommendation, then continue the writer. Handle `GATHER` as in the Spec stage. On `PLAN WRITTEN`, record its path and its `Recommended execution` line under `## Artifacts`.

Present the plan for approval with the recorded `Recommended execution` line. Approval accepts that approach unless the user names the other, and is the instruction to execute, with no separate stop; record the approach under `## Approvals`.

## Execute

Plan approval authorizes implementation and every later ticket transition; the recorded `Integration:` line or the owner's answer to the finishing menu authorizes integration. Move any ticket to its in-progress state.

After plan approval the plan file is never edited. Stop for the owner for the merge, a stop the approved plan names, and anything hard to undo: a data model or migration, an API contract used outside the repository, deleting production user data, or anything that stops plan execution on its own, which is an irreversible or destructive operation, a security-sensitive action, or a side effect outside the worktree that the owner has not authorized.

Before you start, add to your task list, in this order: dispatching the selected reviewers with the whole-branch review, saving the records, holding back finishing, reading `references/after-implementation.md`, and then the verification round, finishing the branch, PR readiness and the final report. Then execute the plan at the path `## Artifacts` records, with `superpowers:executing-plans` when the approach recorded at approval is native and `superpowers:subagent-driven-development` otherwise.

Dispatch `design-system-reviewer` when `visual-spec.md` exists, with its path, and each selected `security-reviewer` or `performance-reviewer`, in parallel with the plan's whole-branch review, with its diff, the spec and plan paths and the repository instructions; their findings join that review's list, fixed with it under the same rules. The spec holds the acceptance criteria and the expected-demand profile.

Once that review is clean, before the plan's workspace is deleted, save every ruling and every deferred or parked finding from the plan's progress ledger to `reports/implementation-decisions.md`, writing the file even when there is nothing to save, and append every later ruling to it.

When plan execution then says to use `superpowers:finishing-a-development-branch`, do not use it yet: instead, read `references/after-implementation.md` and follow it, and finish only from its Finishing The Branch stage.

## Resume Rules

Find the last stage from the approvals and artifact paths `packet.md` records and the reports under `reports/`, and refresh the repository, ticket and pull request state. Show the user that stage, its approval dates and the refreshed state, and ask whether to resume after it or from an earlier stage. Never assume an approval the folder does not record. Without a work folder, start from session start.

When `reports/implementation-decisions.md` exists, implementation is finished: never re-enter plan execution. Find the stage from the verification round's reports, written after implementation, and whether a pull request exists; without them, the verification round has not run.

When you resume at verification or a later stage, read `references/after-implementation.md` before acting.

## Stop Conditions

Stop and ask the user when an approval or resume prerequisite is missing, when the work reaches anything hard to undo that Execute lists, or a stop the approved plan names, when a required agent is missing, when the work ends with no pull request, no blocker and no owner's choice to keep or merge the branch, or when a requested mutation lacks its authorization.
