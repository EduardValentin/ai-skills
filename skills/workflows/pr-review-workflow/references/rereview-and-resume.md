# Re-review And Resume

Read this when the PR's work folder already exists. Refresh the PR state first, then decide which applies.

A round folder that holds Markdown files and no JSON is from before the report. Leave it as it is; the report shows only the rounds after it. When the work folder has no `review.json`, run `init` before the next round.

## Resume

When the latest round has no approval under `## Approvals` and the PR head is still the head commit recorded for it, the run stopped partway. Find the last stage whose files the round holds, show the owner that stage and the PR state, and ask whether to resume after it or from an earlier stage. A round that stopped partway in the Markdown form cannot be resumed: tell the owner, and restart it as a new round. When the round is approved but `## Approvals` does not record everything as posted, resume at posting and post only what is not recorded as posted. Never assume an approval the folder does not record.

## Re-review

When the latest round was posted and the author has pushed new commits since, list the new diff as at session start, start the new round with `round`, and record the new head commit under `## Request`. Earlier rounds stay as they are. When the head moved before posting, tell the owner, and start the new round only when they agree; that round was not posted, so tell `pr-reviewer` so and it carries its still-standing findings forward. Re-create the PR worktree at the new head.

Every stage runs again, scoped to the commits since the last reviewed head:

- Gathering dispatches only the `pr` brief, to refresh the PR state, CI and review threads, and reuses the earlier reports.
- The review and QA run in parallel, as in the first round. QA, when it is on, rechecks the earlier failures and the behaviour the new commits change.
- `pr-reviewer` receives the new diff range and the previous round's final `findings.json`, or `findings.md` from before the report, the posted comments and the author's replies, not the whole folder. It records in `earlier` which posted findings are resolved and which still stand, and does not repeat them.
- The questions, the owner's findings, judgement, drafting, approval and posting run as in `SKILL.md`, in the new round folder.
