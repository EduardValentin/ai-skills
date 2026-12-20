# The Development Workflow

This guide walks through how one piece of work goes from a request to a pull
request, what each step does, and where superpowers does the work.

## The idea

Three parts, each with one job:

- **Superpowers supplies the method.** How to brainstorm, plan, implement a
  task, review it and review a branch comes from the superpowers plugin.
- **The `development` workflow supplies the sequence.** A script in T3 Code
  decides who runs, when, on which model, and what happens on each outcome.
  No model makes those decisions.
- **This repository supplies what superpowers lacks.** Behaviour verification
  against the running app, the frontend audit, the security, performance and
  design-system reviews, your rulings, the pull request and its checks.

## The pieces

| Piece | Where | What it is |
|---|---|---|
| `development-workflow` skill | `skills/workflows/development-workflow/` | What your main session does until you approve the plan, and how it starts the workflow |
| `development` workflow | `workflows/development.ts`, installed in `~/.t3/workflows/` | The script that runs everything after plan approval |
| Role prompts | `agents/`, synced to `~/.claude/agents/` | `qa-verifier`, `frontend-auditor`, `security-reviewer`, `performance-reviewer`, `design-system-reviewer`, and the helpers the skill dispatches |
| Superpowers plugin | the plugin's `skills` folder | The prompts and scripts the workflow reads at run time |
| Run ledger | `~/.t3/ledger/development/<run id>.jsonl` | One line per task and per finding |

## Part 1: your session, up to plan approval

You start a session on a top model and work with it directly. The skill keeps
the session's notes in `.development/<work>/packet.md`, never committed.

1. **Session start.** The session creates a worktree with
   `superpowers:using-git-worktrees` and records the base.
2. **Gathering.** With a ticket, it dispatches `context-gatherer` for the
   ticket, then for docs and code in parallel.
3. **Spec.** It holds the design conversation with `superpowers:brainstorming`
   and writes the spec. The spec carries its acceptance criteria and where each
   can be observed. After you approve it, the session asks which of the
   security and performance reviews to run.
4. **Visual direction.** Only when the spec decides how the UI looks:
   `frontend-designer` writes a visual spec and mocks.
5. **Plan.** It writes the plan with `superpowers:writing-plans`. Every task
   has a `### Task <n>: <title>` heading and a `Tier:` line under it. The
   session checks the tasks against each other and recommends how to execute.
6. **Plan approval.** Your approval is the instruction to start the workflow.

## Part 2: the workflow

The session starts the run with `t3 workflow start development`. From here the
script is in charge. Each numbered step below is fixed in the script.

### 1. Read the inputs

The script reads the role prompts from `~/.claude/agents/` and four prompt
templates from the superpowers plugin: the implementer, the task reviewer, the
re-reviewer and the code reviewer. It checks that the plugin's `task-brief`,
`review-package` and `sdd-workspace` scripts exist. A plugin that has changed
shape stops the run here with a message, before any agent starts.

It then reads the plan's task headings and tiers. A plan with no tasks, an
unknown tier or a missing start task stops the run.

### 2. Implement

The tier picks the model: `mechanical` is Sonnet, `integration` is Opus,
`architecture` is Fable. There are two ways to implement, chosen by `execution`.

**`subagent-driven`: one fresh implementer per task, each reviewed.** This is
superpowers' subagent-driven-development loop, with the script in the place of
its controller. For each task:

1. The script runs superpowers' `task-brief` script, which cuts the task's text
   out of the plan into a file, and records the current commit.
2. An implementer runs on superpowers' implementer prompt. It reads the brief,
   implements, tests, commits, reviews its own diff and writes a report file.
3. The script runs superpowers' `review-package` script, which writes the
   task's commits and diff to one file.
4. A task reviewer runs on superpowers' task-reviewer prompt. It checks the
   diff against the brief and the spec, then the code quality.
5. Critical and important findings start a fix round: the implementer fixes,
   and a re-reviewer on superpowers' re-review prompt checks only the fix.
   Rounds one to three resume the same implementer. Round four starts a fresh
   one a tier up, and round five resumes that one. Five rounds is the limit.
6. Minor findings, things the reviewer could not verify from the diff, and
   anything still open after five rounds are handed to the branch review.

**`native`: one implementer for the whole plan.** It is told to follow
`superpowers:executing-plans`: it keeps that skill's ledger, writes each test
before the code, and records its rulings. It skips the skill's own final review
and branch finish, because the workflow does both next.

In both modes an implementer that cannot go on, or that meets a hard-to-undo
step the plan does not spell out, reports blocked. The workflow then asks you:
retry with an answer, skip the task, or stop. A stopped run leaves a ledger
showing the blocked task.

### 3. Review the whole branch

These run at the same time:

- **The branch reviewer**, always, on superpowers' code-reviewer prompt, on
  Fable. It reads the whole branch as one package and decides which of the
  items the task reviews handed over must be fixed.
- **The reviewers you selected**: `security-reviewer`, `performance-reviewer`,
  and `design-system-reviewer` when a visual spec exists.

### 4. Fix the review findings

1. A finding its reviewer marks as depending on your decision is asked first.
2. One fixer takes all remaining findings. On the native path it is the
   implementer, continued. It fixes, rejects with a reason, or says a finding
   needs you.
3. Rejections are recorded, not asked. You read them at the end.
4. A re-reviewer on superpowers' re-review prompt checks each fix and reports
   anything the fix broke.

### 5. Verify the running app

- **`qa-verifier`** exercises the spec's acceptance criteria against the
  running app. It starts the app the way the target repository's own
  instructions say; the workflow knows nothing about the app.
- **`frontend-auditor`** runs the contrast and geometry validators on what the
  change touched, only when the work changes a rendered surface.

Their findings go through the same fix step, and each verifier then rechecks
its own fixed findings.

### 6. Integrate

The summary lists what was implemented, fixed, partly fixed, rejected, left
open and skipped. If anything is open or skipped, the workflow asks you before
it opens a pull request and says what is missing. Otherwise it follows
`integration`: open a pull request, keep the branch, or ask.

For a pull request, an agent pushes and opens it, the workflow waits for the
checks, and failing checks get up to two fix rounds. Nothing merges: you
approve the merge in your session, which dispatches `pr-readiness-checker`.

## When you are asked

Only in these cases:

- an implementer, reviewer or verifier is blocked;
- a reviewer or the fixer says a fix depends on your decision;
- the run is incomplete and would open a pull request;
- `integration` is `ask`.

A blocked question that gets no answer stops the run. Nothing is skipped
silently.

## What comes from where

| Step | Sequence | Method |
|---|---|---|
| Worktree, spec, plan | your session | superpowers skills |
| Task brief, review package | workflow | superpowers scripts |
| Implement a task, review it, re-review a fix | workflow | superpowers prompts |
| Implement the whole plan | workflow | `superpowers:executing-plans` |
| Whole-branch review | workflow | superpowers code-reviewer prompt |
| Fix findings | workflow | `superpowers:receiving-code-review` |
| Security, performance, design-system review | workflow | this repository's prompts |
| QA, frontend audit | workflow | this repository's prompts |
| Your rulings, pull request, failing checks | workflow | the script itself |

The one thing the workflow replaces in superpowers is its controller: the model
that dispatches the agents, waits, and decides what is next.

## How it differs from what you had

| | Before | Now |
|---|---|---|
| Who sequences the work | The session's model, following the skill and superpowers' own instructions | A script |
| Main session | A cheaper model, so the planner lived in a separate `spec-plan-writer` agent | A top model that brainstorms and plans with you directly |
| Spec and plan | Written by `spec-plan-writer`, guarded by a resume hook | Written by your session; the agent and the hook are gone |
| Implementation | Superpowers' loop, run by the session's model as its controller | The same loop, with the script as its controller |
| Implementer model | Chosen by the controller's judgement at each dispatch | Picked per task by the tier the plan gives it |
| Reviews and QA | Dispatched and tracked by the session, each writing a report file, with a reference file of rules for what comes after implementation | Fixed steps that return data; one ledger per run |
| Running the app | Part of the workflow's instructions | The target repository's own instructions |
| Your decisions | Mixed into the session's conversation | A fixed set of questions |
| Skill size | 110 lines, about 720 with its references, scripts and tests | About 50 lines |
| Evaluation runtime, `archive/`, proposals | In the repository | Removed |

## Starting and continuing a run

The session starts the run with a payload. The fields that matter:

| Field | Meaning |
|---|---|
| `project`, `checkout`, `branch`, `base` | The T3 Code project id and the worktree |
| `spec`, `plan` | Absolute paths |
| `superpowers` | The plugin's `skills` folder |
| `execution` | `native` or `subagent-driven`; left out, the run starts at the reviews |
| `reviews` | The optional reviewers to run |
| `rendered` | Whether the work changes a rendered surface |
| `integration` | `pull request`, `keep the branch` or `ask` |
| `instanceId` | The provider instance the agents run on |
| `startAtTask`, `instructions`, `model` | Continue at a task, pass a note to every agent, override every model |

Watch a run with `t3 workflow show <run id>` and answer with
`t3 workflow signal`. A stopped run continues as a new run under a new key:
with `startAtTask` for a per-task run, the same payload for a native one, and
without `execution` when the implementation finished.

## What is not proven yet

Dry runs on a toy repository covered both implementation paths, the task fix
rounds, the branch review and its fixes, the blocked questions and QA. No run
has yet exercised opening a pull request or fixing failing checks from this
version. No run records tokens or durations per agent, so the cost of each
step is not measured.
