# AI Skills

A public collection of portable [Agent Skills](https://agentskills.io/) for
Codex, Claude Code, and other compatible agents, together with the reusable
native-agent prompts that some of those skills rely on.

Skills are organized by subject under `skills/`. Each skill is independently
installable and keeps its instructions, scripts, references, and assets
together. Native agent settings live in [agents/manifest.yml](agents/manifest.yml).

## Quick Start

List the available skills:

```bash
npx skills add EduardValentin/ai-skills --list
```

Check each skill's `compatibility` requirements, then install all skills
globally for Codex, or select individual skills when prompted:

```bash
npx skills add EduardValentin/ai-skills -g -a codex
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

## Workflows

`workflows/` holds [T3 Code workflows](https://github.com/pingdotgg/t3code/blob/main/docs/user/workflows.md):
scripts that run a fixed sequence of agents and leave only the judgement to
them. Copy a workflow into T3 Code's folder to install it:

```bash
cp workflows/development.ts ~/.t3/workflows/
```

`development` takes an approved plan through implementation, review, fixes,
your rulings, verification of the running app and, when asked, a pull request.
When the work changes a rendered surface, the pull request description shows
the QA agent's highlighted screenshots.
It reads the role prompts from the synced agents in `~/.claude/agents`, and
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
