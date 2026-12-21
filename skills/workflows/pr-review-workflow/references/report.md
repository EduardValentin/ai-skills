# The Report

Read this once at session start. The owner reads the whole review in one page, `report.html` in the work folder, which a bundled script builds from the JSON files the agents write.

## The Script

Run the script as `python3 <skill folder>/scripts/review_report.py <command>`, and give its absolute path to the agents `SKILL.md` names.

- `init <work folder> --number <n> --title <title> --url <PR link> --worktree <PR worktree> --checkout <main checkout> --qa on|off` creates `review.json` at session start. With QA on, the report says QA is running until `qa.json` exists; `qa <work folder> on|off` changes it later.
- `round <work folder> --head <head> --base <base> --skipped <paths>` records a round and creates its `round-<n>/` folder. The skipped paths are the diff's bulk files: lockfiles, `*.min.*` and `*.snap` files, paths under `__snapshots__/`, `vendor/`, `dist/` or `build/`, and files marked `linguist-generated` in `.gitattributes`.
- `decide <work folder> drop <id>`, `decide <work folder> severity <id> "<severity>"` and `decide <work folder> verdict "<verdict>"` record the owner's decisions against the latest round, exactly as the owner gave them. `drop` takes only the agent's findings.
- `render <work folder>` checks every JSON file in the work folder and writes `report.html`. It cuts the reading guide's excerpts out of the round's diff in the PR worktree, so an excerpt that shows no change is a problem like any other. Under each excerpt's file name it links the current findings that point into those lines or that the guide names for it.

The validate command to give `qa-verifier` is `python3 <script> validate qa <round folder>/qa.json --files`.

## After Every Stage

Run `render` after every agent reply and every decision, and give the owner the link to `report.html` instead of linking the files behind it, with a few words on what changed. `drafts.md` stays Markdown and is linked on its own at draft approval.

When `render` exits with 1, it writes `report.html` without the invalid files and prints each problem prefixed with its file, such as `round-1/findings.json`. Go back to the agent that last wrote that file, after its reply if it is still running, under the pause rule, with what was printed, and render again once it replies. `reading-guide.json` is written by `pr-reviewer`, `findings.json` by `pr-reviewer` and later by `findings-judge`, `answers.json` and `rectifications.json` by `pr-question-answerer`, and `qa.json` by `qa-verifier`. Exit 2 means nothing was written: `review.json` is missing or invalid, or the script failed. Show the owner its message.
