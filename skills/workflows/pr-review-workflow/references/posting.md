# Posting

Read this once the owner's approval of `drafts.md` is recorded under `## Approvals` in `packet.md`; without that record, do not post.

## Checks

Post from the owner's own account, never the bot's, as `using-github` says for review comments in the owner's voice. First check which account the code-host integration is authenticated as, and stop if it is not the owner's. Then check that the PR head is still the head commit recorded for this round; when it moved, stop and offer a re-review instead of posting on lines that may have shifted.

## Posting the review

Before posting, replace each local worktree link in the drafts with the file path and line, or the host's link to that line, so nothing the colleague reads points at the owner's machine.

Post the approved drafts as one review where the host allows it, with the inline comments, the main comment and the verdict together; otherwise post them one by one and then set the verdict. Then record under `## Approvals` what was posted for this round: the comments, the verdict, and any draft that failed. When no integration can post, stop and leave `drafts.md` for the owner to post by hand. Once posting is done, remove the PR worktree, keep the work folder, and render the report once more so its code links open the main checkout instead of the removed worktree.

## Final Report

Report the PR link, the link to `report.html`, the verdict posted, how many comments were posted, any draft that failed to post and why, and whether QA ran or why it was skipped.

