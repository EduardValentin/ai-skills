# Agent Workspaces

A collection of portable [Agent Skills](https://agentskills.io/) for
Codex, Claude Code, and other compatible agents, together with the reusable
native-agent prompts that some of those skills rely on.

Skills are organized by subject under `skills/`. Each skill is independently
installable and keeps its instructions, scripts, references, and assets
together. Native agent settings live in [agents/manifest.yml](agents/manifest.yml).

## Quick Start

For project-specific installation, follow [Workspace setup](#workspace-setup). The commands below install skills globally.

List the available skills:

```bash
npx skills add EduardValentin/agent-workspaces --list
```

Check each skill's `compatibility` requirements, then install all skills
globally for Codex, or select individual skills when prompted:

```bash
npx skills add EduardValentin/agent-workspaces -g -a codex
```

## Developing

Install Python 3.11+, Node.js 22+ and the test dependencies, then run the gate
before a pull request:

```bash
python3 -m pip install -r requirements-test.txt
(cd skills/abilities/frontend-guidance/scripts && npm ci && npx playwright-core install chromium)
scripts/check
```

`scripts/check` validates workspace selections offline, checks every skill with
the official `skills-ref` tool, and runs the tests under `tests/`.

## Workspace Setup

Git tracks generic examples in [examples/workspaces](examples/workspaces).
All live workspace files stay local under `workspaces/`, including project
maps, instructions, integration settings and knowledge. Back them up separately.
On a fresh clone, run `cp -R examples/workspaces workspaces` once.
Each workspace has a
`workspace.yml` for selections and an `AGENTS.md` for shared guidance.
Keep independent Git clones under `projects/<project>/` and their task
checkouts under `worktrees/<project>/<task>/` inside the workspace.

With Python 3.11+, PyYAML and Git, run `scripts/sync` to prepare local
checkouts and `scripts/sync --check` to check for drift. T3 Code is optional
for local skills, native agents, guidance and Git worktrees. Use
`scripts/sync t3` and `scripts/sync t3 --check` with an authorized local T3
connection for project registration, project MCP drift reporting and workflow installation.
See the [workspace setup and recovery guide](docs/USING-SKILLS.md#workspace-setup)
for the trust requirements and dependencies.

The `npx skills` commands above use the external installer.
Workspace sync manages its own checkout-local outputs. Keep existing
external installations and company tools under their own installer.

## Workflows

`workflows/` holds [T3 Code workflows](https://github.com/pingdotgg/t3code/blob/v0.1.17/docs/user/workflows.md).
Select a workflow in `workspace.yml` and run `scripts/sync t3` to install it
in the running T3 environment. Enable Workflows in that environment.

`development` takes an approved plan through implementation, review, fixes,
your rulings, verification of the running app and, when asked, a pull request.
When the work changes a rendered surface, the pull request description shows
the QA agent's highlighted screenshots.
It resolves role prompts from the selected project’s workspace configuration and
writes one line per task and per finding to `~/.t3/ledger/development/`. Its
payload is the `Payload` schema at the top of the file. Start it with:

```bash
t3 workflow start development --key <ticket-or-slug> --input '<json>'
```

The method is superpowers' own; the workflow only fixes who runs when. A
`Tier:` line under a task's heading picks its model: `mechanical` (Sonnet),
`integration` (Opus, the default) or `architecture` (Fable).

## Documentation

- [Using the skills](docs/USING-SKILLS.md) covers installation, selection,
  updates, removal, native agents, and optional T3 project sync.
- [Creating skills](docs/CREATING-SKILLS.md) explains how to write, test, and
  retire a skill.

Behaviour and trigger evaluation was removed on 20 December 2026. Its code is
preserved in the archived `ai-skills-eval-runtime` repository.
