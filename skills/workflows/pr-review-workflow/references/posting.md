# Posting

Read this once the owner's approval of `drafts.md` is recorded under `## Approvals` in `packet.md`; without that record, do not post.

## Checks

Post from the owner's own account, never a bot identity, and never through `github-bot-interaction`. First check which account the code-host integration is authenticated as, and stop if it is not the owner's. Then check that the PR head is still the head commit recorded for this round; when it moved, stop and offer a re-review instead of posting on lines that may have shifted.

## Posting the review

Post the approved drafts as one review where the host allows it, with the inline comments, the main comment and the verdict together; otherwise post them one by one and then set the verdict. When no integration can post, stop and leave `drafts.md` for the owner to post by hand. Then remove the PR worktree and keep the work folder.

## Final Report

Report the PR link, the verdict posted, how many comments were posted, any draft that failed to post and why, and whether QA ran or why it was skipped.

