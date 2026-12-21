---
name: pr-review-workflow
description: Use when reviewing a colleague's pull request end to end, from gathering its context to posting approved review comments in the owner's voice, or resuming or re-reviewing a pull request whose work folder already exists.
compatibility: >-
  Requires code-host access and tracker access when the PR links a ticket, Python 3, and the agents `context-gatherer`, `pr-reviewer`, `pr-question-answerer`, `findings-judge` and `review-comment-drafter`; without one of them, stop at its stage and name it. Without `fix-implementer`, the findings are only drafted as comments. Without `qa-verifier`, QA is skipped and the final report says so. Uses `writing-in-owner-voice` through the drafter; without it, stop at drafting.
---

# PR Review Workflow

## Scope

Review one pull request written by a colleague, ending with review comments and a verdict posted from the owner's account once approved. When the owner asks for it, the findings are fixed in the code first, and only what still stands is drafted.

## Orchestrator Rules

You are the orchestrator. You dispatch agents, carry their results between stages, talk to the owner, and run the mechanical steps a stage names. You never read code to analyse it, answer the owner's questions, judge a finding, or write findings or drafts; passing an agent's questions to the owner and their replies back is relaying, not answering. Never set a model or an effort when you dispatch an agent; each agent's definition pins them.

Every agent replies with a result word, then the paths it wrote. Give every agent but the gatherer and the drafter the work folder, the round folder, the PR worktree and the report script's path. After every reply, render the report and link it as `references/report.md` describes.

Record every reply by running `scripts/agent_pause.py` with `replied <work folder> <agent> <agent id>`. Before going back to an agent, run it with `next <work folder> <agent>` and continue the agent it names, or dispatch a fresh one when it says so or the harness cannot continue it.

## Work Folder

Keep the review's files in `.pr-review/<pr-number>/` in the checkout the session runs in, never committed, adding `.pr-review/` to the file printed by `git rev-parse --git-path info/exclude` when it is not listed; never edit `.gitignore`. `review.json` holds the PR's facts and the owner's decisions; `packet.md` holds `## Request`, `## Gathered context` and `## Approvals`, each approval with its round number; `reports/` holds the agent reports you save. Each review round keeps its JSON files and `drafts.md` in its own `round-<n>/` folder.

## Session Start

The session must run in a clone of the PR's repository; otherwise stop and say so. Read `references/report.md`. When the work folder already exists, read `references/rereview-and-resume.md` and follow it. Otherwise name the session `Review PR <number> <title>` and record the PR link under `## Request`.

Ask the owner once whether QA runs, defaulting to yes. Take the head and base from the code host's source and destination commits, never a local merge base, so a merged pull request is reviewable. Check out the PR head in a git worktree created by the repository's and the user's worktree rules, copy an untracked `CLAUDE.md` or `AGENTS.md` from the main checkout, and record the head commit under `## Request`.

List the diff with `git diff --numstat <base>...<head>` and mark the bulk files `references/report.md` names as skipped. When the rest exceeds 2,000 changed lines, warn the owner and ask whether to continue. Then run `init` with the owner's QA answer, then `round`.

## Gathering

Dispatch `context-gatherer` with the `pr` brief and the PR link, then twice in parallel with the `docs` and `code` briefs, passing the PR report and, for `code`, the worktree path and the base. Append each report verbatim under `## Gathered context`. On `BLOCKED`, tell the owner which access is missing and wait.

## Review And QA

QA runs only when the owner kept it on, the code report names a start command and `qa-verifier` is available; otherwise run `qa off`. Then copy the gitignored environment and config files the app needs from the main checkout into the worktree, and install dependencies with the repository's documented command.

In one message, dispatch `pr-reviewer` with the diff range and the skipped list, and `qa-verifier` with the start command and local URL from the code report, the PR description and its acceptance criteria in place of an approved plan, the diff range, `round-<n>/qa.json` as its results path and the validate command `references/report.md` gives, so they run in parallel. Save QA's report under `reports/`. On the reviewer's `BLOCKED`, relay what it needs.

Show a `QA cannot proceed` result to the owner, who supplies what is missing or says to continue without QA, recorded with `qa off`. When both have replied and QA's verdict is `BUGS FOUND`, send the failed checks to `pr-question-answerer` as a QA-failures batch.

## Reading, Questions And Your Findings

Invite the owner to read the PR from the reading guide, ask questions in batches and state findings of their own. Send each question batch, numbered, to `pr-question-answerer` under the pause rule, naming the earlier question's id for any the owner calls a follow-up. The owner reads the answers in the report: when the answerer replies, render and link the report, naming the question ids it answered, and never repeat or summarise an answer in the conversation. When the owner asks what a name in the code means, such as a library's class or an enum constant, send it to `pr-reviewer` under the pause rule to add to the reading guide's appendix as a term, so the report links every mention of the name to its explanation. For the owner's own findings, follow `references/owner-findings.md`. The loop ends when the owner has nothing more to ask or add.

Whenever the owner drops an agent finding or changes a severity or the verdict, record it with `decide` as given; it is judged only when the owner asks. Drop the owner's own findings through `findings-judge`, as `references/owner-findings.md` says.

## Simplification Pass

Run this only when the owner asks for it. Dispatch `pr-reviewer` for a simplification pass with the diff range, keeping the test files in.

For a second opinion, dispatch another `pr-reviewer` in the same message, on another provider when the harness has one, with a folder under `reports/` as its round folder and only `findings.json` to write. Then continue the first under the pause rule with that file to merge, and tell the owner what it left out and why.

## Findings Judgement

Whenever a reply leaves proposals in `rectifications.json`, whatever the batch or result word, run this stage before going on, so the owner reads current findings: copy `findings.json` to `findings-<k>.json` and dispatch `findings-judge`. Relay the judge's line for each proposal with the report link. On `JUDGED`, rename `rectifications.json` to `rectifications-<k>.json`. On `OWNER FINDING REJECTED`, follow `references/owner-findings.md` first. When the owner overrules a judgement, continue `findings-judge` under the pause rule with their instruction.

## Fixes

When the owner has nothing more to ask or add, ask whether the findings are fixed in the code or only drafted as comments, and which findings the fixing leaves out. For comments only, go to drafting.

Otherwise dispatch `fix-implementer` with the findings to leave out, `pr-<number>-review-fixes` as the local branch and `reports/fixes-<n>.md` as its report path. It commits in the PR worktree and never pushes. On `BLOCKED`, relay what it needs.

Then have the fixes checked, never the whole pull request again. Start a round with `round`, taking the fixes' head as the head and keeping the pull request's base, so the reading guide covers the whole pull request after the fixes, and record it under `## Request`. Dispatch `pr-reviewer` for a fix check with the range from the head before the fixes to the fixes' head, the previous round's `findings.json` and the implementer's report, saying the previous round was not posted. Tell the owner which findings are resolved, which still stand and what the fixes introduced.

Send the findings that stand or are new back to `fix-implementer` under the pause rule and check again in a new round, until none is left or the owner stops the loop. A finding the implementer left goes to the owner with its reason, and the owner decides whether it is dropped, fixed another way or kept as a comment.

The commits stay local until the owner says whether to push them and where. Drafting then covers only the findings that still stand; when none does, the review ends there.

## Drafting

Dispatch `review-comment-drafter` with the work folder and the round folder. On `DRAFTED`, go to draft approval. On `QUESTIONS`, send the findings it names to `pr-question-answerer` as a question batch from the drafter, then continue the drafter pointing at `answers.json`.

## Draft Approval

Link `drafts.md`. The owner may edit it, ask for changes, which go to the drafter under the pause rule, drop drafts or change the verdict. Record the approval under `## Approvals` with the owner's words and the date.

## Posting

Once the approval is recorded, read `references/posting.md` and follow it.
