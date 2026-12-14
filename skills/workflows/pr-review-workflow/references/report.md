# The Report

Read this once at session start. The owner reads the whole review in one page, `report.html` in the work folder, which a bundled script builds from the JSON files the agents write. The script only records, validates and renders; what happens next is decided by `SKILL.md`, the agents and the owner.

## The Script

The script is `scripts/review_report.py` in this skill's folder. Run it as `python3 <skill folder>/scripts/review_report.py <command>`, and give its absolute path to the agents `SKILL.md` names, who know it as the report script they are given.

- `init <work folder> --number <n> --title <title> --url <PR link> --worktree <PR worktree> --checkout <main checkout>` creates `review.json` at session start.
- `round <work folder> --head <head> --base <base> --skipped <paths>` records a round and creates its `round-<n>/` folder. The skipped paths are the diff's bulk files: lockfiles, `*.min.*` and `*.snap` files, paths under `__snapshots__/`, `vendor/`, `dist/` or `build/`, and files marked `linguist-generated` in `.gitattributes`.
- `decide <work folder> drop <id>`, `decide <work folder> severity <id> "<severity>"` and `decide <work folder> verdict "<verdict>"` record the owner's decisions against the latest round, exactly as the owner gave them.
- `render <work folder>` checks every JSON file in the work folder and writes `report.html`.

`validate` and `example` are for the agents. The validate command to give `qa-verifier` is `python3 <script> validate qa <round folder>/qa.json --files`.

## After Every Stage

Run `render` after every agent reply and every decision, and give the owner the link to `report.html` instead of linking the files behind it, with a few words on what changed, such as new answers or a judged finding. `drafts.md` stays Markdown and is linked on its own at draft approval.

When `render` exits with 1, it writes nothing and prints each problem prefixed with its file, such as `round-1/findings.json`. Go back to the agent that last wrote that file, under the pause rule, with what was printed, and render again once it replies. `findings.json` is written by `pr-reviewer` and later by `findings-judge`, `answers.json` and `rectifications.json` by `pr-question-answerer`, and `qa.json` by `qa-verifier`.
