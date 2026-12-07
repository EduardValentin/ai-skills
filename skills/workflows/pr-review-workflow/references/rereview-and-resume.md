# Re-review And Resume

Read this when the PR's work folder already exists. Refresh the PR state first, then decide which applies.

## Resume

When the latest round has no approval under `## Approvals` and the PR head is still the head commit recorded for it, the run stopped partway. Find the last stage whose files the round holds, show the owner that stage and the PR state, and ask whether to resume after it or from an earlier stage. When the round is approved but `## Approvals` does not record everything as posted, resume at posting and post only what is not recorded as posted. Never assume an approval the folder does not record.

## Re-review

When the latest round was posted and the author has pushed new commits since, start a new `round-<n>/` folder and record the new head commit under `## Request`. Earlier rounds stay as they are. When the head moved before posting, tell the owner, and start the new round only when they agree; that round was not posted, so tell `pr-reviewer` so and it carries its still-standing findings forward. Re-create the PR worktree at the new head.

Every stage runs again, scoped to the commits since the last reviewed head:

- Gathering dispatches only the `pr` brief, to refresh the PR state, CI and review threads, and reuses the earlier reports.
- QA, when it is on, rechecks the earlier failures and the behaviour the new commits change.
- `pr-reviewer` receives the new diff range and the previous round's final `findings.md`, the posted comments and the author's replies, not the whole folder. It checks which earlier comments were addressed and does not repeat them.
- The question loop, judgement, drafting, approval and posting run as in `SKILL.md`, in the new round folder.
