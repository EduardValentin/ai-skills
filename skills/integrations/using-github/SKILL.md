---
name: using-github
description: Use when a task writes to GitHub, such as a commit, a push, a branch, a pull request, a screenshot or other attachment, a label, a merge, a comment, or a reply in a review thread.
compatibility: >-
  Requires Git and `gh` 2.99.0 or later, logged in as the owner. Comments posted as the bot also need Bash, openssl, Python 3 and the GitHub App settings: GH_BOT_APP_ID, GH_BOT_INSTALLATION_ID and GH_BOT_PRIVATE_KEY_PATH, or their `ai-skills.gh-bot` Keychain entries on macOS.
---

# Using GitHub

The owner's account does everything on GitHub except one thing: a comment an agent writes is posted by the bot. The owner's account is the `gh` login and the Git identity already configured, so never set `user.name`, `user.email` or `GH_TOKEN` for the owner's work.

| Scenario | Identity | How |
|---|---|---|
| Commit | owner | `git commit` |
| Push, or create or delete a branch | owner | `git push` |
| Open a pull request | owner | `gh pr create --title <title> --body-file body.md` |
| Add screenshots to a pull request | owner | `--attach` on `gh pr create` or `gh pr edit`, as described below |
| Edit a title, description, label or reviewer | owner | `gh pr edit` |
| Merge | owner | `gh pr merge`, only after the owner approves that merge |
| Post review comments in the owner's voice | owner | as `pr-review-workflow` describes |
| Comment on a pull request or an issue | bot | `gh pr comment` or `gh issue comment`, with the bot token |
| Reply in a review thread | bot | `gh api repos/<owner>/<repo>/pulls/<number>/comments/<id>/replies -f body=<text>`, with the bot token |
| Read anything | owner | `gh pr view`, `gh pr checks`, `gh api` |

## Attaching Screenshots

Put the images beside the description file and reference each one where it belongs, as `![what it shows](./settings-saved.png)`. Then pass every image to the command:

```bash
gh pr create --title "<title>" --body-file body.md \
  --attach ./settings-saved.png --attach ./settings-error.png
```

`gh` uploads each file and rewrites its reference to the uploaded image. Give every image a different file name. GitHub rejects an upload made with the bot token, so attaching is always the owner's.

When the upload fails, or the repository is not on GitHub, open the pull request without the images and say so in your report.

## Posting As The Bot

Mint a token for each comment and give it to that one command:

```bash
GH_TOKEN="$(<skill-root>/scripts/get-bot-gh-token.sh)" gh pr comment <number> --body-file comment.md
```

Never print the token, store it, or reuse it for a second command. When the script fails or the comment is refused, return the comment's text as an unposted draft with the error. Never post it from the owner's account instead.
