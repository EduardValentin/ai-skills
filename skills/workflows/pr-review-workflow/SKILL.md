---
name: pr-review-workflow
description: Use when reviewing a colleague's pull request end to end, from gathering its context to posting approved review comments in the owner's voice, or resuming or re-reviewing a pull request whose work folder already exists.
compatibility: >-
  Requires code-host access and tracker access when the PR links a ticket, Python 3, and the agents `context-gatherer`, `pr-reviewer`, `pr-question-answerer`, `findings-judge` and `review-comment-drafter`; without one of them, stop at its stage and name it. Without `qa-verifier`, QA is skipped and the final report says so. Uses `writing-in-owner-voice` through the drafter; without it, stop at drafting.
metadata:
  ai-skills-category: procedural
  ai-skills-invocation: manual
  status: experimental
  allows_tool_references: "true"
---

# PR Review Workflow

## Scope

Review one pull request written by a colleague, ending with review comments and a verdict posted from the owner's account after the owner approves them.

Session start -> Gathering -> QA -> Review -> Reading and questions -> Findings judgement -> Drafting -> Draft approval -> Posting -> Final report

## Orchestrator Rules

You are the orchestrator. You dispatch agents, carry their results between stages, talk to the owner, and run the mechanical steps a stage names. You never read code to analyse it, answer the owner's questions, judge a finding, or write findings or drafts. Never set a model or an effort when you dispatch an agent; each agent's definition pins them.

Every agent writes its output to files and replies with a result word on the first line and the paths it wrote. Present files to the owner as links instead of repeating their contents.

Record every reply by running `scripts/agent_pause.py` with `replied <work folder> <agent> <agent id>`. Before going back to an agent, run it with `next <work folder> <agent>` and continue the agent it names, or dispatch a fresh one when it says so or the harness cannot continue it.

## Session Title

Name the session after the PR, such as `Review PR 482 Add password reset`. If it cannot be set, say so and continue.

## Work Folder

Keep the review's files in `.pr-review/<pr-number>/` in the checkout the session runs in, never committed. Before creating it, add `.pr-review/` to the file printed by `git rev-parse --git-path info/exclude` when it is not listed; never edit `.gitignore`. `packet.md` holds `## Request`, `## Gathered context`, `## Decisions` and `## Approvals`, and `reports/` holds the agent reports you save. Record every decision and approval with its round number. Each review round keeps `findings.md`, `reading-map.md`, `answers.md`, `rectifications.md` and `drafts.md` in its own `round-<n>/` folder.

## Session Start

The session must run in a clone of the PR's repository; otherwise stop and say so. When the work folder already exists, read `references/rereview-and-resume.md` and follow it. Otherwise set the title, create the folder and round one, and record the PR link under `## Request`.

Ask the owner once whether QA runs, defaulting to yes. Check out the PR head in a git worktree created by the repository's and the user's worktree rules, copy an untracked `CLAUDE.md` or `AGENTS.md` from the main checkout, and record the head commit under `## Request`.

## Gathering

Dispatch `context-gatherer` with the `pr` brief and the PR link. Then dispatch it twice in parallel, with the `docs` brief and the `review` brief, passing the PR report. Append each report verbatim under `## Gathered context`. On `BLOCKED`, tell the owner which access is missing and wait.

## QA

Run QA only when the owner kept it on and the review report names a start command. Then copy the gitignored environment and config files the app needs from the main checkout into the worktree, and install dependencies with the repository's documented command. Dispatch `qa-verifier` with the work folder path, the worktree, the acceptance criteria from the PR report and the diff range, and save its report under `reports/`. Show a `QA cannot proceed` result to the owner, who supplies what is missing or says to continue without QA.

## Review

List the diff with `git diff --numstat <base>...<head>`. Mark as skipped the lockfiles, `*.min.*` and `*.snap` files, paths under `__snapshots__/`, `vendor/`, `dist/` or `build/`, and files marked `linguist-generated` in `.gitattributes`. When the rest exceeds 2,000 changed lines, warn the owner and ask whether to continue.

Dispatch `pr-reviewer` with the work folder, the round folder, the worktree, the diff range and the skipped list. On `REVIEWED`, link `reading-map.md` and `findings.md`. On `BLOCKED`, relay what it needs.

## Reading And Questions

Invite the owner to read the PR with the reading map and send questions in batches. Send each batch, numbered, to `pr-question-answerer` under the pause rule; a fresh answerer picks up from `answers.md`. On `ANSWERED`, link the new answers. The loop ends when the owner has no more questions, or skips it.

Changes the owner decides directly, such as dropping a finding, changing a severity or changing the verdict, are recorded under `## Decisions` and never go to `findings-judge`.

## Findings Judgement

When `rectifications.md` is empty or absent, skip this stage. Otherwise copy `findings.md` to `findings-<k>.md`, dispatch `findings-judge`, and on `JUDGED` rename `rectifications.md` to `rectifications-<k>.md`, so later batches judge only new rectifications. Link the judgement to the owner. An overrule is recorded under `## Decisions` naming the copy that holds the original text, `findings-<k>.md` or `rectifications-<k>.md`.

## Drafting

Dispatch `review-comment-drafter` with the work folder and the round folder. On `DRAFTED`, go to draft approval. On `QUESTIONS`, send the findings it names to `pr-question-answerer` as a batch, run the findings judgement when that adds rectifications, then continue the drafter pointing at `answers.md`.

## Draft Approval

Link `drafts.md`. The owner may edit it, ask for changes, which go to the drafter under the pause rule, drop drafts or change the verdict. Record the approval under `## Approvals` with the owner's words and the date. Nothing is posted before it.

## Posting

Once the approval is recorded, read `references/posting.md` and follow it.

## Stop Conditions

Stop and ask the owner when a required agent or access is missing, when the approval for posting is not recorded, or when the account or the PR head check fails.
