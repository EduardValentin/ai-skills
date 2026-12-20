---
name: development-workflow
description: Use when coordinating one piece of development work from intake, or resuming it at a stage its work folder evidences.
compatibility: >-
  Requires the superpowers plugin, T3 Code with the `development` workflow installed, and repository, pull request and tracker access. Without the `t3` command, stop after plan approval and say so.
---

# Development Workflow

Coordinate one piece of development work, with or without a ticket, from intake to a pull request. Do not use it for a batch of work items.

Session start -> Gathering -> Spec -> Visual direction -> Plan -> Plan approval -> the `development` workflow -> Report

You hold the design conversation and write the spec and the plan yourself. Only a plan the owner has been shown can be approved: agreement with a decision or a recommendation approves nothing unwritten.

## Work Folder

Each piece of work keeps its files, never committed, in `.development/<work>/` in the session's checkout, where `<work>` is the ticket id or a short kebab-case slug. Before creating it, add `.development/` to the file `git rev-parse --git-path info/exclude` prints when it is not listed there.

`packet.md` has the headings `## Request`, `## Base`, `## Review selection`, `## Gathered context`, `## Decisions`, `## Approvals`, `## Artifacts` and `## Run`. Record each question you ask with its answer under `## Decisions`, and each approval, in the owner's words and dated, under `## Approvals`. The designer's `visual-spec.md` and `mocks/` live beside it. Always give agents absolute paths.

## Session Start

Check that the superpowers skills are available; if not, stop and say so. Name the chat session by the ticket id and title, or a short request title. Create the work folder and record the request.

Fetch the remote and set up an isolated workspace with `superpowers:using-git-worktrees` on the default branch or the branch the owner names; starting this workflow is the owner's consent. Record the base ref, commit and worktree path under `## Base`, with `Integration: pull request` or `Integration: keep the branch` when the owner's first message says which, and `Integration: not stated` otherwise. Do not ask.

## Gathering

When the work has a ticket, dispatch `context-gatherer` with the `ticket` brief first. Then dispatch it twice in parallel, with the `docs` and `code` briefs, passing the request, the ticket id, any ticket report, and the worktree path and base. Record each report's path under `## Gathered context`. On `BLOCKED`, tell the owner which access is missing, and wait.

## Spec

Hold the design conversation with `superpowers:brainstorming` and write the spec in the worktree, untracked. The spec states its acceptance criteria and where each can be observed, and the expected demand when the performance review is likely. Once the owner approves it, recommend which of `security-reviewer` and `performance-reviewer` to run, with a reason each, in one multi-select question, and record the selection under `## Review selection`.

## Visual Direction

Skip this stage when the spec decides nothing about how the UI looks. Otherwise dispatch `context-gatherer` with the `design` brief, then `frontend-designer` with the spec's path, that report's path, the paths of `visual-spec.md` and `mocks/`, and any inspiration the owner supplied. On `MOCKS`, show the owner the mocks and continue the designer with their pick or their reasons for rejecting all. On `BLOCKED`, say what the designer could not see, and wait. Nobody approves the visual spec.

## Plan

Write the plan with `superpowers:writing-plans` in the worktree, untracked. Every task has a `### Task <n>: <title>` heading, with a `Tier:` line directly under it, and ends by running the checks the repository's instructions name:

- `mechanical`: one or two files, fully specified;
- `integration`: several files, existing patterns to match, or debugging;
- `architecture`: decisions about how the code is structured, or broad knowledge of the codebase.

Plan several small edits of the same shape as one task, so they share one review. Before you present the plan, check every task that uses what an earlier task produces against it, and settle each conflict in the plan with the spec as the authority.

Present the plan with the execution approach you recommend: `subagent-driven`, where every task gets a fresh implementer and its own review, for tasks that stand apart, or `native`, where one implementer does the whole plan, for a few closely related tasks. Approval accepts that approach unless the owner names the other, and is the instruction to start.

## Start The Workflow

Move any ticket to its in-progress state, then start `t3 workflow start development --key <work> --input '<json>'` and record the run id under `## Run`. The payload:

| Field | Value |
|---|---|
| `project` | the T3 Code project's id, not its path |
| `checkout`, `branch`, `base` | from `## Base` |
| `spec`, `plan` | their absolute paths |
| `reviews` | the selection, plus `design-system-reviewer` when `visual-spec.md` exists |
| `rendered` | whether the work changes a rendered surface |
| `visualSpec` | its path, when it exists |
| `integration` | `pull request`, `keep the branch`, or `ask` for `not stated` |
| `execution` | `native` or `subagent-driven`, as approved |
| `instanceId` | this session's provider instance |
| `superpowers` | the superpowers `skills` folder, the parent of the base directory a superpowers skill showed when you loaded it |

Watch the run. Take each question it asks to the owner and answer it with `t3 workflow signal` in their words; never answer a ruling yourself unless the owner told you to. When the run ends, report the pull request, its checks, what is open, partly fixed or skipped, and every finding the fixer rejected with its reason, and move the ticket to its review state when a pull request exists.

Merge only on the owner's explicit approval, by dispatching `pr-readiness-checker` in `merge` mode with the work branch, the ticket id and the run's ledger file as evidence that must be present. On `PR READY`, move the ticket to its done state.

## Resume

Before plan approval, find the stage from `packet.md` and show it to the owner with its approval dates. After it, show the state of the run under `## Run` with `t3 workflow show`. A stopped run continues as a new one under a new key such as `<work>-2`:

- stopped in a `subagent-driven` implementation: set `startAtTask` to the task its ledger shows as `blocked`, and name every task the owner skipped in `instructions`;
- stopped in a `native` implementation: start it the same way again; the implementer does not redo what the branch holds;
- stopped after the implementation: leave `execution` out, so the run starts at the reviews. Never assume an approval the folder does not record.
