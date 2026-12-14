# PR Review Workflow Design

## Intent

The owner reviews pull requests written by colleagues. They want a workflow skill, `pr-review-workflow`, that prepares that review for them: it gathers context, tests the ticket in the running app, has the most capable model review the change, helps the owner read and understand the PR themselves, and turns the agreed findings into short review comments in the owner's voice, which are posted only after the owner approves them.

It follows the same ideology as `development-workflow`: the main session is an orchestrator that dispatches agents, carries their results between stages and talks to the user, and never judges, reads code to analyse it, or writes review content itself. It has no ties to `development-workflow` and does not hand work to it.

The owner's overriding priority is the highest quality of work per token spent.

## Goals

- One PR per run, from a PR link or number, ending with review comments and a verdict posted on the PR.
- Context gathering, QA, review, question answering, findings judgement and drafting are all delegated.
- One review on the top tier (Fable) at a fixed medium effort.
- A reading map that lets the owner read the PR themselves in a sensible order.
- A question-and-answer loop where the owner can clarify the implementation or the findings without paying to re-dispatch the reviewer.
- Comment drafts that a human reads easily, in the owner's voice, approved in one Markdown file before anything is posted.
- Works with any code host the session can reach, such as GitHub or Bitbucket.
- Re-review of the same PR after new commits, covering only what changed.

## Non-goals

- Fixing the PR, or handing findings to `development-workflow`.
- Dynamic effort or PR complexity scoring. Considered and dropped by the owner in favour of a fixed medium effort.
- Several specialised reviewers (security, performance, cleanliness). One reviewer covers the PR.
- Provider-specific posting code. The skill says "post the comments"; the agent uses whatever integration is available (CLI, MCP, API).

## Anti-goals

- Anything posted, or any PR state changed, before the owner approves the drafts file.
- Comments posted under a bot identity.
- Draft comments that read like machine output: build numbers, commit hashes, line numbers in the prose, run ids, or claims the findings do not support.
- Re-dispatching the Fable reviewer to answer questions.
- An orchestrator that reads code, answers the owner's questions, or edits findings or drafts itself.
- Top-tier tokens spent on mechanical work, bulk files, or re-reading what is already written down.

## Approaches

**Effort.** Considered: a complexity judge that scores critical areas, inward dependencies and security/performance concerns, choosing reviewer variants as the implementer sizing does. Chosen by the owner: a fixed medium effort, which keeps the reviewer a normal agent with its settings in `agents/manifest.toml`.

**Who writes the drafts.** Considered: the Fable reviewer drafts directly, saving one agent, or a separate mid-tier drafter writes from Fable's findings. Chosen by the owner: the mid-tier drafter, because it is cheaper, provided the findings are detailed enough to draft from without re-reading the code. The orchestrator drafting was ruled out because it breaks the orchestrator rule.

**Posting.** Considered: a bundled posting script with a machine-readable drafts file and per-provider handling. Chosen by the owner: no provider handling; the orchestrator posts using the integrations available in the session, from the owner's account.

**Changing findings after questions.** Chosen by the owner: the question answerer only collects proposed rectifications; a fresh top-tier judge decides them, and only when the list is not empty.

**Cost review.** A Fable judge reviewed this design for quality per token. The owner accepted all ten of its recommendations; they are folded into the stages below.

## Lifecycle

Session start -> Gathering -> Review and QA (in parallel, QA optional) -> Reading, questions and your findings -> Findings judgement (only with rectifications) -> Drafting -> Draft approval -> Posting -> Final report

Since this design, the agents write JSON files that a bundled script renders into one `report.html`, QA runs beside the review, and the owner can state findings of their own, which are always judged. The stage sections below keep the original Markdown design for its reasoning; `SKILL.md` and its references describe the current flow.

### Agent replies

Every agent writes its output to files in the work folder and replies with a result word on the first line and the paths it wrote, nothing more. The orchestrator presents files to the owner by link rather than repeating their contents. Every agent reply is recorded with the pause rule below.

### Continuing agents across pauses

The owner reads and thinks between batches of questions and between draft revisions, usually for longer than the model's prompt cache lasts. The skill bundles a copy of `development-workflow`'s `agent_pause.py` (skills are self-contained). Before going back to the answerer or the drafter, the orchestrator runs it: while the cache is warm, it continues the same agent; once cold, it dispatches a fresh one, which reads its earlier work from the files it wrote (`answers.md`, `drafts.md`). An agent never relies on its transcript for anything that is not in its files.

### Session start

The orchestrator names the session after the PR (for example `Review PR 482 Add password reset`), creates the work folder, and records the PR link under `## Request` in `packet.md`. The session must run in a clone of the PR's repository; otherwise the orchestrator stops and says so.

It asks the owner once whether QA runs, defaulting to yes, and records the answer.

It checks out the PR head in a git worktree created by the repository's and the user's worktree rules (for this owner, `~/worktrees/<repo>/pr-<number>`), copying an untracked `CLAUDE.md` / `AGENTS.md` from the main checkout, and records the head commit it checked out under `## Request`. This worktree is where QA runs the app and where agents read the code.

### Gathering

`context-gatherer` gets two additions:

- a new `pr` brief: the PR's title, description, base and head branches, CI check status, and existing review threads, and, when the PR links a ticket, the ticket's goals and acceptance criteria, all in one dispatch;
- a `review` variant of the `code` brief that returns only the repository instructions, the app start command and URL, the decision log and the expected-demand profile, since the diff already names the affected areas.

The orchestrator dispatches the `pr` brief first, then `docs` and the `review` code brief in parallel. Each report is appended verbatim under `## Gathered context`. On `BLOCKED`, the orchestrator tells the owner what access is missing and waits.

### QA

Runs only when the owner kept QA on and the code report names a start command; otherwise it is skipped and the final report says so. Only then does the orchestrator copy the gitignored environment and config files the app needs from the main checkout into the worktree and install dependencies with the repository's documented command.

`qa-verifier` (existing) runs against the PR worktree with the work folder path, the ticket's acceptance criteria from the `pr` report, and the diff range (not the diff itself). Its report is saved under `reports/`. A `QA cannot proceed` result is shown to the owner, who can supply what is missing or say to continue without QA. QA results are not drafted on their own; they go to the reviewer.

### Review

Before dispatch, the orchestrator lists lockfiles and generated, vendored and snapshot files in the diff (from `git diff --numstat`) as skipped, and warns the owner when the remaining diff exceeds 2,000 changed lines.

`pr-reviewer` (new, top tier, medium effort, read-only apart from its output files) receives the work folder path, which holds the gathered context and the QA report, plus the worktree path, the diff range and the skipped-file list. It writes two files.

`findings.md`: one entry per finding. Every finding has an id (`F1`, `F2`, ...), the file and line or line range as a clickable link, a placement (`inline` when the line is in the diff, otherwise `main comment`; PR-level findings are `main comment`), severity (`blocking`, `should fix` or `nit`), and what is wrong. Detail scales with severity:

- `blocking` and `should fix` also carry why it matters, with the concrete case that breaks (the input, the state and the outcome), the evidence as references to the code it read and checked (not quoted code), and a suggested fix when it has one;
- a `nit` is one line with its link and a fix.

QA failures the reviewer confirms become findings too. The file ends with a proposed verdict (`approve`, `request changes` or `comment`) and one line on why.

`reading-map.md`, for the owner only and never posted:

- **Reading map**: only the files that matter for the implementation, in a suggested reading order. Each has a clickable link and a short description of what its changes do, and, when useful, how it ties to other files.
- **Appendix**, with a size cap: lower-priority background, such as the meaning of enums or constants the PR uses and where they are normally used, so the engineer's choice makes sense, and classes or code outside the PR that help explain it, each with a link.

Fable writes both in one pass because it has already read everything the map needs.

Clickable references use Markdown links relative to the work folder's location, in the form `[path/to/file.ts:42](<relative path>/path/to/file.ts#L42)`, pointing into the PR worktree, so they open the PR's version of the file.

### Reading and questions

The orchestrator links `reading-map.md` and `findings.md` and invites the owner to read the PR and send questions in batches. Each batch goes to `pr-question-answerer` (new, high tier, read-only apart from its output files), which receives the work folder path and the worktree path and may read code. It never receives or resumes the Fable reviewer's session.

It appends each batch's answers to `answers.md`. Every answer is written clearly and concisely, in plain, non-terse prose, and reads as one single train of thought that explains the issue and its implications, not as a list of fragments. It appends to `rectifications.md` any change the answers imply: withdraw a finding, correct one, or add one, each with its reason and `file:line` evidence.

The orchestrator links the new answers. The loop ends when the owner says they have no more questions; the owner may also skip it.

Changes the owner decides directly, such as "drop F3", "make F5 a nit" or "change the verdict", are recorded under `## Decisions` and never go to the judge.

### Findings judgement

When `rectifications.md` is empty or absent, this stage is skipped. Otherwise the orchestrator copies `findings.md` to `findings-<n>.md` and dispatches `findings-judge` (new, top tier, medium effort). It reads only `rectifications.md`, the findings each one names, and the evidence each one cites, plus whatever code it needs to check that evidence. It accepts or rejects each rectification with a reason, edits only the affected entries of `findings.md`, updates the verdict when the accepted changes alter it, and writes its decisions under a trailing `## Judgement` heading in `findings.md`, which the drafter skips. The orchestrator then renames `rectifications.md` to `rectifications-<k>.md`, so a later batch re-runs the judge only for new rectifications.

The orchestrator links the judge's decisions. When the owner overrules one, it is recorded under `## Decisions`, not sent back to the judge.

### Drafting

`review-comment-drafter` (new, mid tier, `writing-in-owner-voice` preloaded) turns `findings.md` into `drafts.md`, treating `## Decisions` in `packet.md` as overriding `findings.md`. It rewords and condenses only, never adds a claim the findings do not support, and does not read the diff: each finding's placement says where it goes. When a finding is too thin to draft, it returns `QUESTIONS` naming it; the orchestrator sends those findings to the answerer as a question batch, runs the judge if that adds rectifications, then continues the drafter pointing at `answers.md`.

Each inline draft is headed by a clickable link to its file and line, and its body follows the owner's template:

1. the issue, stated clearly in one line;
2. a brief one or two line description;
3. optionally, a recommendation.

The body leaves out mechanical details: build numbers, commit hashes, line numbers, run ids, and internal finding ids. `main comment` findings go into the review's main comment with their link. The file ends with the verdict and the main comment draft.

### Draft approval

The orchestrator links `drafts.md`. The owner may edit it directly, ask for changes (sent to the drafter under the pause rule), drop drafts, or change the verdict. Approval is recorded under `## Approvals` with the owner's words and the date. Nothing is posted before that.

### Posting

Comments are posted from the owner's own account, never a bot identity, and `github-bot-interaction` is not used. Before posting, the orchestrator checks that:

- the integration is authenticated as the owner, and stops otherwise;
- the PR head is still the commit recorded at session start; when it moved, it stops and offers a re-review instead of posting on lines that may have shifted.

It then posts the approved drafts as one review where the host allows it (inline comments, the main comment and the verdict together), otherwise as individual comments plus the verdict, using whatever code-host integration the session has. When no integration can post, it stops and says so, leaving `drafts.md` for the owner to post by hand. It then removes the PR worktree. The work folder stays, for re-review.

### Final report

The PR link, the verdict posted, the number of comments posted, any draft that failed to post and why, and whether QA ran or why it was skipped.

## Work folder

`.pr-review/<pr-number>/` in the checkout the session runs in, never committed, excluded through the file printed by `git rev-parse --git-path info/exclude`, not `.gitignore`. Each review round keeps its own files in `round-<n>/`; `packet.md` and `reports/` are shared across rounds.

| File | Written by |
|---|---|
| `packet.md` | orchestrator: `## Request` (PR link, reviewed head commit per round), `## Gathered context`, `## Approvals` |
| `review.json` | report script: the PR's facts, the rounds, and the owner's drop, severity and verdict decisions |
| `report.html` | report script, rendered after every stage |
| `reports/<agent>-<n>.md` | orchestrator, saving agent reports |
| `round-<n>/findings.json`, `findings-<k>.json` | `pr-reviewer`, then `findings-judge`; copies by the orchestrator |
| `round-<n>/reading-map.json` | `pr-reviewer` |
| `round-<n>/answers.json` | `pr-question-answerer` |
| `round-<n>/rectifications.json`, `rectifications-<k>.json` | `pr-question-answerer`; copies by the orchestrator |
| `round-<n>/qa.json`, `qa/` | `qa-verifier` |
| `round-<n>/drafts.md` | `review-comment-drafter`, then owner edits |

## Re-review and resume

These rules live in a reference file loaded only when the work folder already exists, so `SKILL.md` stays within budget.

**Re-review.** Owner's decision: when the author pushes new commits after a posted review, the owner starts the same workflow again on the same PR. The orchestrator finds the existing work folder and starts a new round. Every stage runs again, scoped to the commits since the last reviewed head. Gathering refreshes only the `pr` brief (PR state, CI, threads). The reviewer receives the previous round's final `findings.md`, the comments posted, and the author's replies, not the whole folder; it checks whether earlier comments were addressed and does not repeat them. QA, when on, rechecks the earlier failures and the behaviour the new commits change.

**Resume.** As in `development-workflow`: find the last stage whose files and approvals the current round records, refresh the PR state, show the owner where the run stopped, and ask whether to resume there. If the PR head moved since the review, say so and offer a re-review instead.

## Agents

| Agent | Status | Tier | Effort | Access |
|---|---|---|---|---|
| `context-gatherer` | existing; add the `pr` brief, the `review` code variant and the `pr-review-workflow` group | mid | medium | read-only |
| `qa-verifier` | existing; add the group | mid | medium | workspace-write |
| `pr-reviewer` | new | top | medium | writes only its output files |
| `pr-question-answerer` | new | high | medium | writes only `answers.md` and `rectifications.md` |
| `findings-judge` | new | top | medium | writes only `findings.md` |
| `review-comment-drafter` | new | mid | medium | writes only `drafts.md`; preloads `writing-in-owner-voice` |

Canonical prompts live under `agents/` with entries in `agents/manifest.toml`, synced with `scripts/sync_native_agents.py`. Each prompt fits the owner's prompt budget: readable in two to three minutes, plain sentences, no rule piles.

## Constraints

- Skill source at `skills/workflows/pr-review-workflow/SKILL.md`, with `references/rereview-and-resume.md`, `references/posting.md` (posting and the final report, loaded once drafts are approved) and a `scripts/agent_pause.py` copy. Experimental, `metadata.allows_tool_references: "true"`, `ai-skills-invocation: manual`, with `compatibility` naming the required agents and the fallback when one is missing: stop at that stage, as `development-workflow` does for its core agents; a missing `qa-verifier` means QA is skipped and the final report says so.
- `SKILL.md` is a medium-complexity skill: about 2-4 minutes to read.
- `scripts/ai-skills validate ci-all` passes. No model-backed eval runs.
- `docs/INDEX.md` and any skill catalogue in the docs list the new skill.

## Left to the builder

- Exact wording and output formats of the four new agent prompts, within the fields above.
- The appendix size cap.
- The exact heading layout of `drafts.md`, as long as each draft shows its link, the three-part body, and the verdict and main comment at the end.
