---
name: development-workflow
description: Use when coordinating one piece of development work from intake, or resuming it at a stage its work folder evidences.
compatibility: >-
  Requires the superpowers plugin, which the writer follows for the design and the plan and the session for executing the plan. Without it, stop at session start and say so. Also needs repository, PR, CI and tracker access, Python 3 and this repository's workflow agents. Without `spec-plan-writer` or `plan-reviewer`, stop at that stage; a generic subagent given its role replaces another missing agent. Architecture plan review needs `inspect-architecture-workflow` and is otherwise not offered.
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

Session start -> Gathering -> Spec approval -> Visual direction -> Plan -> Plan review -> Plan approval -> Implementation -> Selected reviewers -> Verification -> Parity step (prototype-backed work) -> PR readiness -> Final report

Approval is specific to an artifact the user has been shown. Agreement with a decision, a recommendation or progress so far does not approve a spec or a plan that has not been written.

## Session Rules

Up to plan approval, each stage is done by the agent it names, and you never write or edit the spec or plan. Act on each agent's result: a workflow agent's first-line return word, or a reviewer's or verifier's `Verdict` line.

When an agent returns `QUESTIONS`, or a finding marked as needing the user, take it to the user and never answer it yourself. Ask a writer's questions one at a time, and every question of one review round together: one question picker, up to four questions each, with any further pickers right after, continuing once all are answered. Record each question and answer under `## Decisions` in `packet.md`, and each approval, in the user's words and dated, under `## Approvals`.

Send `revise spec` and `revise plan` to `spec-plan-reviser`, or to `spec-plan-writer` when it is missing, with the paths of the spec and, once written, the plan.

Record every agent reply by running `scripts/agent_pause.py` with `replied <work folder> <agent> <agent id>`. Before you go back to an agent, run it with `next <work folder> <agent>`, and continue the agent it names or dispatch a new one, as you also do when the harness cannot continue it. A new agent gets its stage's inputs and its earlier findings. The script is in this skill's folder. Run it only for the agents this skill names.

## Work Folder

Each piece of work keeps its files, never committed, in `.development/<work>/` in the session's checkout, where `<work>` is the ticket id or a short kebab-case slug of the request. Before creating it, add `.development/` to the file `git rev-parse --git-path info/exclude` prints when it is not listed, rather than editing the tracked `.gitignore`.

| File | Holds |
|---|---|
| `packet.md` | the headings `## Request`, `## Reviewer selection`, `## Gathered context`, `## Decisions`, `## Approvals` and `## Artifacts` |
| `visual-spec.md` | the designer's visual spec, verbatim |
| `reports/<agent>-<n>.md` | each gate report, where `<n>` is the round number |
| `reports/implementation-decisions.md` | the decisions you made on the user's behalf during implementation, and the findings you left open |

For the work folder, the spec and the plan, always give absolute paths in the checkout that holds them, the one where they were written, even when an agent works in a worktree.

## Session Start

First check that the superpowers plugin's skills are available, and stop and say so when they are not. Name the chat session by the ticket id and title, or a short title of the request, as soon as you know them, and say so if it cannot be set. Create the work folder, and record the request under `## Request`.

Ask the user once which reviewers run and record it under `## Reviewer selection`. Offer these: `code-cleanliness-reviewer`, `acceptance-criteria-reviewer`, `design-system-reviewer`, `security-reviewer`, `performance-reviewer`, and architecture plan review. None is selected by default. Gathering can start while you wait for the answer.

## Gathering

When the work has a ticket, dispatch `context-gatherer` with the `ticket` brief first. Then dispatch it twice in parallel, with the `docs` and `code` briefs, passing the request, the ticket id and any ticket report.

On `GATHERED`, append the report verbatim under `## Gathered context`. It is evidence for the writer, never direction: when it proposes an approach, scope or decision, continue the gatherer, ask it for a report of facts only, and record that report instead. On `BLOCKED`, tell the user which access is missing, and wait until they grant it or say to continue without it.

## Spec

Dispatch `spec-plan-writer` in `spec` mode with the work folder path. Act on its first line:

- `QUESTIONS`: show the user the writer's message as written, and continue the writer with their answer.
- `GATHER`: dispatch `context-gatherer` with each brief the writer names and what it asks to look for, append each report under `## Gathered context`, then continue the writer.
- `SPEC WRITTEN`: record its path under `## Artifacts`, then present the spec to the user for approval.

When the user asks for changes instead, record them under `## Decisions` and send a `revise spec`.

## Visual Direction

When the `UI appearance decision` line at the end of the spec is `none`, skip this stage. Otherwise dispatch `frontend-designer` with the spec's path, the brief below, the app's start command and local URL from the code report, and any inspiration the user supplied:

- `new app or page`: send an `Explore` brief, show the user the mockups, and send their pick or mix back for the visual spec.
- `changes existing UI`: send a `Decide` brief.

Save the visual spec verbatim to `visual-spec.md`. Picking a mockup is not approval; the visual spec is approved with the plan.

## Plan And Plan Review

Continue the writer in `plan` mode with the spec's path. On `QUESTIONS`, relay each question with its evidence, options and the writer's recommendation, then continue the writer. Handle `GATHER` as in the Spec stage. On `PLAN WRITTEN`, record its path under `## Artifacts`, then dispatch `plan-reviewer` with the work folder path and the paths of the spec and the plan.

When architecture plan review is selected, also invoke `inspect-architecture-workflow` with `plan-review` and follow its flow with the plan's path and the upcoming changes the spec or the plan states. Ask its questions together with the plan reviewer's questions of the same round, and send the findings it gives the plan's author in a `revise plan`. Give its agents the project's decision log when the code report names one. Only the user may accept an architecture finding, through the model edit the flow names. When the project has no architecture model, the flow stops before any review; ask the user to choose: run `inspect-architecture-workflow` with `baseline` now and then continue with the plan review, or continue without an architecture plan review. Continuing without it removes architecture plan review from the selection, so later revisions neither re-enter the flow nor ask again; record `architecture review: not run, no baseline` under `## Decisions`. Never pass that gate silently, and never create the model on your own initiative.

Act on the plan reviewer's first line:

- `CLEAN`: the review passes.
- `CHANGES REQUIRED`: a `spec gap` finding sends the round through change recovery as a change to behaviour, with its other findings in the plan revision that follows. Otherwise ask the user every finding marked as needing the user, send the settled findings and the answers in one `revise plan`, and dispatch `plan-reviewer` again with the earlier findings and the headings the revision changed. After two such revisions, relay every finding still open, record the answers, and send one last `revise plan`.

Present the plan for approval with the plan reviewer's last result, and the architecture verdict when that review ran.

## Execute

The user's instruction to execute the approved plan authorizes implementation, every later ticket transition, and pushing the work branch and opening its pull request. It never authorizes a merge. Record it under `## Approvals`, and move any ticket to its in-progress state.

Before you start, add the stages after implementation to your task list, in place of choosing how to integrate the branch: selected reviewers, verification, the parity step when the work is prototype-backed, and PR readiness. Then execute the approved plan at the path `## Artifacts` records.

## After Implementation

These stages start when the plan is implemented and its own review and fixes are finished. Do not ask how to integrate the finished branch; continue here. First save `reports/implementation-decisions.md`, before you discard any notes you kept during implementation, then save every report these stages return under `reports/`.

### Selected Reviewers

Dispatch every selected reviewer agent, if any, in parallel with the whole diff of the work branch against its base, the paths of the spec and the plan, and the repository instructions. The spec holds the acceptance criteria and the expected-demand profile.

### Verification

Once the selected reviewers' findings are settled, or at once when none is selected, dispatch `qa-verifier` with the paths of the spec and the plan, the diff of the work branch, the path of the checkout that holds the work branch, and the app's start command, which runs in that checkout, and local URL: always all of them, and never narrow its job, such as to test where it can. When the work changes a rendered surface, dispatch `frontend-auditor` alongside it with the same inputs, the routes and states the work changes, and, when the visual spec's `basis` is `new`, the note that the visual direction is new. The two share one running app: tell each to use the app at that URL when it is already serving, so that neither starts a second copy on the same port.

Passing automated checks never satisfies this stage. `CLEAN` passes; `BUGS FOUND` and `FINDINGS` go to Findings below. Get any missing input, including one a `QA cannot proceed` or `BLOCKED` reply names, from `context-gatherer` with the `code` brief, or from the user when the gatherer cannot find it or only the user holds it; then dispatch the verifier again.

### Parity Step

When the spec's `Prototype-backed` line says `yes`, dispatch `parity-verifier` after verification passes, with the inputs the plan records for it: the committed parity files, this session's parity folder, the routes, states and breakpoints, and the theme when there is more than one. Add the URLs of the running apps when they already run. Every row of its report not at `MATCH` or `EXPECTED`, `BLOCKED` included, is a finding.

### Findings

Handle each finding from these stages as you handle any review feedback or bug, except that you never fix it in this session: a dispatched agent makes the fix. The reviewer or tester that raised a finding rechecks its fix once, given its prior report and the fix's commit range; take whatever is still open after that to the user.

## PR Readiness

Dispatch `pr-readiness-checker` in `check` mode with the work folder path, the paths of the spec and the plan, the work branch and the ticket id. Once its reply names an open pull request, move the ticket to its review state. Act on its first line:

- `PR READY`: report the readiness result to the user.
- `PR NOT READY`: handle its findings as in Findings above, then dispatch the checker again.
- `PR BLOCKED`: tell the user which surface is inaccessible and which evidence is still needed.

Merge only on the user's explicit approval, by dispatching the checker in `merge` mode. Its `PR READY` means the merge is done and the checks on the merge commit passed: then move the ticket to its done state. `PR NOT READY` is handled as above. Never dismiss a comment or review thread without the user's explicit approval.

## Change Recovery

Record each change under `## Decisions`. A revision the plan reviewer or the architecture flow asks for is a change only to the plan. A spec gap is a change to behaviour. For any other change, ask the user which of the three below it is, and route it by their answer:

- for a change to scope, behaviour or acceptance criteria, send a `revise spec`, and have the spec, any visual spec and the plan approved again;
- for a change only to the plan, send a `revise plan`, and have the plan reviewed and approved again;
- for a change to the visual direction, dispatch `frontend-designer` for a new visual spec, then send a `revise plan`.

When the reviser's reply says `Re-review: not needed`, skip the plan re-review.

## Resume Rules

Find the last stage from the approvals and artifact paths `packet.md` records and the reports under `reports/`, and refresh the repository, ticket and pull request state. Show the user that stage, its approval dates and the refreshed state, and ask whether to resume after it or from an earlier stage. Never assume an approval the folder does not record. Without a work folder for the work, start from gathering.

## Final Report

End with a summary of the request and ticket, the approved spec and plan, the implementation status, the pull request link or its blocker, the readiness result, the ticket state, the assumptions the spec lists, the decisions and open findings in `reports/implementation-decisions.md`, and the open findings and follow-ups in the readiness checker's last report.

## Stop Conditions

Stop and ask the user when an approval or resume prerequisite is missing, when superpowers is not available or a required agent is missing, when the work ends with no pull request and no blocker, or when a requested mutation lacks its authorization.
