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

## Documentation

- [Using the skills](docs/USING-SKILLS.md) covers installation, selection,
  updates, removal, and native agents.
- [Creating skills](docs/CREATING-SKILLS.md) explains how to write, test, and
  retire a skill.

Behaviour and trigger evaluation was removed on 20 December 2026. Its code is
preserved in the archived `ai-skills-eval-runtime` repository.
