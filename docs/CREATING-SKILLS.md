# Creating Skills

A skill follows the public [Agent Skills specification](https://agentskills.io/specification).
This page covers how this repository lays skills out and what to do before a
pull request. The writing guidelines, such as reading-time targets and when to
split a skill into reference files, are in `AGENTS.md`.

## Where A Skill Lives

Each skill is one self-contained folder, `skills/<group>/<skill>/`. Anything the
skill needs at run time stays inside it, even when another skill has similar
logic. The group only aids navigation: `workflows` holds skills that coordinate
several steps or agents, and single-job skills go in `abilities` or `integrations`.

```text
skills/<group>/<skill>/
├── SKILL.md
├── scripts/       optional executable code
├── references/    optional pages the agent reads when they apply
└── assets/        optional templates and other resources
agents/            native-agent prompts and manifest.yml
tests/skills/      tests of bundled scripts
workflows/         T3 Code workflows that run fixed sequences of agents
workspaces/        workspace selections and shared checkout guidance
```

## Frontmatter

`SKILL.md` starts with YAML frontmatter. `name` and `description` are required.
Optional fields are `compatibility`, `license`, `allowed-tools`, and `metadata`.
The name is lowercase and hyphenated, and it matches the folder name.

```yaml
---
name: example-skill
description: >-
  Use when a user needs a specific outcome, including the intents and nearby
  wording that should activate this skill.
compatibility: Requires the `gh` CLI.
---
```

Use `compatibility` to state what the skill needs and what happens when it is
missing.

## The Description

The agent sees only the name and description until it selects the skill, so the
description decides when the skill runs. Write it around what the user is trying
to do, start with "Use when", and include the closely related phrases a user
might say. Keep it specific enough that unrelated requests do not trigger it.

## Scripts And Tests

Scripts in `scripts/` should run without prompts, document their dependencies,
and give useful `--help` and error messages. Never put credentials or personal
paths in a skill.

Tests for a script bundled in a skill go in
`tests/skills/<skill>/`. Tests cover scripts only. Never write a test that reads
skill prose, a reference page, or an agent prompt.

## Agents Used By A Skill

A skill that relies on a native agent has the prompt in `agents/` and an entry
in `agents/manifest.yml`. Add each entry to the `agents` list and set its
`tier` using the `tiers` mapping. Keep model names out of prompts and skills. Use
`preload_skills` to list skills the agent loads, and `groups` to tag the agent
for `--group` filtering. After changing agents, run:

```bash
python3 scripts/sync_native_agents.py push
python3 scripts/sync_native_agents.py check
```

## Workspace Delivery

Select the skill by folder name in `workspaces/<workspace>/workspace.yml`.
Put a project-specific skill under the clone's directory name in
`projects`. Keep shared guidance in the workspace's `AGENTS.md` and leave
project instructions in the project repository.

Run `scripts/sync` and `scripts/sync --check` in a disposable checkout to
verify local installations. T3 Code is only needed to exercise its project
registration, MCP drift reporting and workflow installation. Use its
authorized connection with `scripts/sync t3` and `scripts/sync t3 --check`.
Sync binds managed workflows to their workspace when it installs them.
Keep versions with unfinished runs available and raise the version for new
runs when changing the workflow. Keep installer
outputs and credentials outside the tracked source. The public
`npx skills` commands use an external installer. See the
[workspace setup and recovery guide](USING-SKILLS.md#workspace-setup).

### Check the pilot revision

Use a disposable Git checkout with the pilot head checked out and the
intended base in its history. Set `pilot_base` and `pilot_head` to those
commit IDs. From the disposable checkout, verify the revision, confirm a
clean worktree and check the committed patch.

```sh
test "$(git rev-parse HEAD)" = "$pilot_head" &&
  git merge-base --is-ancestor "$pilot_base" "$pilot_head" &&
  test -z "$(git status --porcelain)" &&
  git diff --check "$pilot_base...$pilot_head"
```

Record both revisions and the result with the pilot evidence.

## Retiring A Skill

Delete the skill's folder; git history keeps it. Remove existing installs with
`npx skills remove <skill> -g`. Delete the prompts and manifest entries of agents
used only by that skill, run the sync, and delete its tests under
`tests/skills/`.

## Before A Pull Request

Branch from the current `origin/main` and run `scripts/check`. This is the
repository gate. It checks selections offline, validates skills and runs
the script tests.
