# AI Skills

A public collection of portable [Agent Skills](https://agentskills.io/) for
Codex, Claude Code, and other compatible agents, together with the reusable
native-agent prompts that some of those skills rely on.

Skills are organized by subject under `skills/`. Each skill is independently
installable and keeps its instructions, scripts, references, and assets
together.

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

Install Python 3.11 or newer and the test dependencies, then run the gate
before a pull request:

```bash
python3 -m pip install -r requirements-test.txt
scripts/check
```

`scripts/check` validates every skill with the official `skills-ref` tool and
then runs the tests under `tests/`.

## Workflows

`workflows/` holds [T3 Code workflows](https://github.com/pingdotgg/t3code/blob/main/docs/user/workflows.md):
scripts that run a fixed sequence of agents and leave only the judgement to
them. Copy a workflow into T3 Code's folder to install it:

```bash
cp workflows/development.ts ~/.t3/workflows/
```

`development` takes an approved plan through implementation, review, fixes,
your rulings, verification of the running app and, when asked, a pull request.
It reads the role prompts from the synced agents in `~/.claude/agents`, and
writes one line per task and per finding to `~/.t3/ledger/development/`. Its
payload is the `Payload` schema at the top of the file. Start it with:

```bash
t3 workflow start development --key <ticket-or-slug> --input '<json>'
```

The method is superpowers' own; the workflow only fixes who runs when. A
`Tier:` line under a task's heading picks its model: `mechanical` (Sonnet),
`integration` (Opus, the default) or `architecture` (Fable).

Each run starts by moving its pinned Claude models to the newest version of the
same family in T3 Code's model catalogue, and keeps those models until it ends.

## Newest models for the Codex agents

Claude agents name a model family, so they follow new releases on their own.
Codex agents name an exact version. `scripts/update_codex_models.py` moves the
installed ones to the newest version of the same family. To run it before every
Claude Code session, add it to `hooks` in `settings.json`:

```json
"SessionStart": [
  {
    "matcher": "startup",
    "hooks": [
      { "type": "command", "command": "python3 <repository>/scripts/update_codex_models.py", "timeout": 10 }
    ]
  }
]
```

`sync_native_agents.py check` then reports the moved agents as out of date until
`agents/manifest.toml` names the same version.

## Documentation

- [Using the skills](docs/USING-SKILLS.md) covers installation, selection,
  updates, removal, and native agents.
- [Creating skills](docs/CREATING-SKILLS.md) explains how to write, test, and
  retire a skill.

Behaviour and trigger evaluation was removed on 20 December 2026. Its code is
preserved in the archived `ai-skills-eval-runtime` repository.
