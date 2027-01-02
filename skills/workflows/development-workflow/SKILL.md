---
name: development-workflow
description: Use when coordinating one piece of development work from intake, or resuming it.
compatibility: >-
  Requires the superpowers plugin, T3 Code with the `development` workflow installed, and repository, pull request and tracker access. Without the `t3` command, stop after plan approval and say so.
---

# Development Workflow

Coordinate one piece of development work, never a batch of work items.

You hold the design conversation and write the spec and the plan yourself. Only a plan the owner has been shown can be approved: agreement with a decision or a recommendation approves nothing unwritten.

## Work Folder

Reports and `mocks/` go, never committed, in `.development/<work>/` in the session's checkout, where `<work>` is the ticket id or a short kebab-case slug. Before creating it, add `.development/` to the file `git rev-parse --git-path info/exclude` prints when it is not listed there. Always give agents absolute paths.

## Session Start

Name the chat session by the ticket id and title, or a short request title. Fetch the remote and use the default branch or the branch the owner names as the base. Starting this workflow authorizes checkout setup.

When the T3 project is registered at `<ai-skills>/workspaces/<workspace>/projects/<project>`, use a workspace worktree. From the ai-skills checkout, run `scripts/worktree create <workspace> <project> <task> --base <base>` if the task checkout does not exist. This prepares it under `workspaces/<workspace>/worktrees/<project>/<task>`. Run `scripts/worktree verify <workspace> <project> <task>` and use the path it prints. If verification fails, resolve checkout setup before gathering or planning.

For projects outside a managed workspace, use `superpowers:using-git-worktrees` to set up an isolated checkout. Create the work folder once the checkout is ready.

## Gathering

When the work has a ticket, dispatch `context-gatherer` with the `ticket` brief first. Then dispatch it twice in parallel, with the `docs` and `code` briefs, passing the request, the ticket id, any ticket report, and the worktree path and base. On `BLOCKED`, tell the owner which access is missing, and wait.

## Spec

Hold the design conversation with `superpowers:brainstorming` and write the spec in the worktree, untracked. The spec states its acceptance criteria and where each can be observed, and the expected demand when the performance review is likely. Once the owner approves it, recommend which of `security-reviewer` and `performance-reviewer` to run, with a reason each, in one multi-select question.

## Visual Direction

Skip the designer if the story already has mockups or the UI follows an established pattern. Use the existing design directly. Involve the designer only when new design work is needed. Limit the brief to what is still open.

When needed, send the spec, relevant references and `mocks/` path to `frontend-designer`. Ask `context-gatherer` for a `design` brief only if context is missing. Show the mocks and wait for the owner’s pick. If they reject all, send their feedback to the designer. On `BLOCKED`, resolve the missing input first.

## Plan

You own component choices, design-system changes, accessible implementation and tests. Link the chosen design in the plan and include any interaction details the mock leaves out. Skip a separate visual spec.

Write the plan with `superpowers:writing-plans` in the worktree, untracked. Every task has a `### Task <n>: <title>` heading, with a `Tier:` line directly under it, and ends by running the checks the repository's instructions name:

- `mechanical`: one or two files, fully specified;
- `integration`: several files, existing patterns to match, or debugging;
- `architecture`: decisions about how the code is structured, or broad knowledge of the codebase.

When `superpowers:writing-plans` hands the plan off for execution, start the workflow below instead of executing the plan yourself.

## Start The Workflow

Move any ticket to its in-progress state, then start `t3 workflow start development --key <work> --input '<json>'`. The payload:

| Field | Value |
|---|---|
| `project` | the T3 Code project's id, not its path |
| `checkout`, `branch`, `base` | the verified workspace worktree path for managed projects, its branch, and the commit it started from |
| `spec`, `plan` | their absolute paths |
| `reviews` | the selected reviews plus `design-system-reviewer` for rendered changes |
| `rendered` | whether the work changes a rendered surface |
| `designReference` | absolute path to the existing or chosen mock, when available |
| `designerReview` | true only for substantial new UI or redesigns prototyped by the designer for this story. The designer reviews QA screenshots. |
| `integration` | `pull request` only when the owner explicitly requests publication. Otherwise pass `keep the branch` so older runs also stay local. |
| `execution` | `subagent-driven`, or `native` when the owner chose inline execution |
| `instanceId` | this session's provider instance |
| `superpowers` | the superpowers `skills` folder, the parent of the base directory a superpowers skill showed when you loaded it |

Watch the run. Take each question it asks to the owner and answer it with `t3 workflow signal` in their words; never answer a ruling yourself unless the owner told you to. When the run ends, report its summary in full with the pull request and its checks, and move the ticket to its review state when a pull request exists.

Merge only on the owner's explicit approval, by dispatching `pr-readiness-checker` in `merge` mode with the work branch. On `PR READY`, move the ticket to its done state.

## Resume

Before plan approval, continue from the spec and the plan the worktree holds, and never assume an approval the conversation does not show. After it, show the run with `t3 workflow show`. A stopped run says how to continue it.
