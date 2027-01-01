# Installing skills and agents

Keep skills and agents inside the workspace that needs them. Avoid
account-wide installations. Use the workspace root that contains
`workspace.yml` for the paths below.

## Provider-specific files

Codex reads `.agents/skills/<name>/SKILL.md` and `.codex/agents/<name>.toml`.
Claude reads `.claude/skills/<name>/SKILL.md` and `.claude/agents/<name>.md`.
Start a fresh session after changing agents. Keep private files out of
the shared catalog and avoid names owned by sync.

## Shared skills

Run either command from a managed
checkout with `AW` set to the absolute agent-workspaces path. Pass a local
skill directory or use `--` followed by the installer and its arguments.

```sh
"$AW/scripts/workspace-skills" /absolute/path/to/my-skill
"$AW/scripts/workspace-skills" -- npx skills add owner/repo --skill my-skill -g -a codex claude-code -y
```

The installer stages trusted commands in a temporary home, saves each
self-contained skill under the workspace’s private `skills/` directory,
and links it once for each provider. Use absolute paths for local inputs.
Move the source directory out and run `scripts/sync` to remove it.
Discovery options do not redirect global install commands. Check for
global standalone skills with `scripts/workspace-skills --check`.
