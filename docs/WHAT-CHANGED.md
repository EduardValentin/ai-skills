# What Changed

This guide explains how the development workflow moved, in December 2026, from
a session that followed prose to a script that runs fixed steps. Read it to
understand why the workflow looks the way it does. For each step in detail, see
[The development workflow](DEVELOPMENT-WORKFLOW.md).

## Where it started

On 18 December the repository had 435 files, and most of them did not help a
piece of work get done:

- **An evaluation runtime.** A validation CLI, schemas, a config file and
  Docker-based evals. It reported a lot and told you little.
- **An archive.** 238 files of retired skills and proposals.
- **A long `AGENTS.md`.** About 1,700 words that every session read.
- **A prose-driven workflow.** The `development-workflow` skill was about
  1,700 words plus two reference files and a script. The session's model read
  it and acted as the orchestrator: it dispatched every agent, tracked every
  report file, and decided what came next.
- **A separate planner.** The orchestrating session ran on a cheaper model, so
  the spec and the plan were written by a `spec-plan-writer` agent, with a hook
  that guarded how it was resumed.
- **Report files everywhere.** Each agent wrote a Markdown report and a handoff
  section, and the session read them to decide what to do.

The cost was unpredictability. The same request could take a different path
each time, because a model was deciding the sequence, and the instructions it
followed were long enough that parts of them were skipped.

## The goals you set

1. The evaluation framework must not create noise.
2. Follow where the industry is converging.
3. Move procedural steps into deterministic workflows, and leave only
   judgement to models.
4. Drop the orchestrator agent.
5. Measure what each step contributes.
6. Cut most of `AGENTS.md`.

You later put it in one sentence: a deterministic, predictable workflow with
the best software quality per token.

## What was done, in order

| Step | Pull request | What it changed |
|---|---|---|
| 1 | #106 | The evaluation runtime left the repository and was archived in a separate one. `AGENTS.md` was cut to about 300 words. |
| 2 | #107 | The archive folder and the old proposals were deleted. |
| 3 | #108 | The validation CLI became `scripts/check`: skill conformance and the unit tests, nothing else. |
| 4 | #109 | The first T3 Code workflow, `post-implementation`: review, fixes, your rulings, QA and the pull request as scripted steps. |
| 5 | #110 | The workflow stopped knowing how to run any app. The target repository's own instructions say how. |
| 6 | #111 | The recheck covers only what was fixed, and the frontend audit covers only what the change touched. |
| 7 | #112 | The workflow now also implements the plan, with superpowers as the method. The skill ends at plan approval. The planner agent, its hook and the notes file are gone. |

Two things happened outside this repository. `eli-coach-platform` got one
command that starts an isolated local environment, so QA agents stop getting
stuck on setup. And GEN-310 was the first real work taken through the workflow
to a merged pull request.

## The five ideas behind the result

**1. A script decides the sequence.** Who runs, when, on which model, and what
happens on each outcome is code in `workflows/development.ts`. A model never
chooses the next step, so two runs of the same plan take the same path.

**2. Superpowers is the method.** Brainstorming, planning, implementing a task,
reviewing it and reviewing the branch all use superpowers' own skills, prompts
and scripts. The workflow replaces one thing in superpowers: the controller,
the model that used to dispatch its agents. Nothing in this repository restates
what superpowers already tells an agent.

**3. Agents return data.** Each agent call declares the shape of its result,
and T3 Code refuses a result that does not fit. This is why the report
templates and handoff sections could be deleted from the prompts, and why the
script can branch on a severity or a status instead of reading prose.

**4. The main session is a top model.** With no orchestration left to do, the
session can be the best model you have, and it holds the design conversation
and writes the spec and the plan itself. Cheaper models do the mechanical
tasks, picked by the `Tier:` line the plan gives each task.

**5. You are asked a fixed set of questions.** A blocked agent, a finding that
needs your decision, and how to integrate when something is unverified. A
finding the fixer rejects is not asked; you read it at the end.

## Before and after

| | Before | Now |
|---|---|---|
| Who sequences the work | The session's model, following the skill | A script |
| Main session | A cheaper model that orchestrates | A top model that brainstorms and plans with you |
| Spec and plan | Written by `spec-plan-writer`, guarded by a hook | Written by your session |
| Implementation | Superpowers' loop, with the session as controller | The same loop, with the script as controller |
| Implementer model | The controller's judgement at each dispatch | The tier the plan gives each task |
| Reviews and QA | Dispatched by the session, each writing a report file | Fixed steps that return data, with one ledger per run |
| Running the app | Instructions inside the workflow | The target repository's own instructions |
| Your decisions | Mixed into the conversation | A fixed set of questions |
| Notes between stages | A `packet.md` the session kept up to date | None; the workflow's input carries what it needs |
| Continuing a stopped run | Instructions in the skill | The stop message says what to change |
| `development-workflow` skill | About 1,700 words, plus references and a script | About 780 words, one file |
| `AGENTS.md` | About 1,700 words | About 300 words |
| Repository | 435 files | About 120 files |

## Your workflow today

1. Start a session on a top model and describe the work.
2. The session gathers context, brainstorms the spec with you, and asks which
   optional reviews to run.
3. If the work changes how the UI looks, the designer produces mocks and a
   visual spec.
4. The session writes the plan. You approve it and choose how it is executed:
   one implementer per task with a review after each, or one implementer for
   the whole plan.
5. The session starts the workflow. From here the script runs implementation,
   the branch review, fixes, QA, and the pull request.
6. You answer the questions it asks, and read the summary at the end.
7. You review the pull request and say when to merge.

## What is not done

- **Measurement.** The ledger records tasks and findings but not tokens or
  time per agent, so step impact cannot be compared yet. This waits for the
  retrospective skill.
- **Parts never exercised by a run.** Opening a pull request from the
  development workflow, the failing-checks loop, and fix rounds four and five.
- **The pull request review workflow** still runs as a prose-driven session.
