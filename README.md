# Agent Workspaces

This repository holds reusable skills, specialist agents and T3 Code workflows.
Each workspace chooses which tools its projects share. Projects can add their own.

Git tracks each workspace’s `AGENTS.md` and `CLAUDE.md`. The workspace
configuration, project clones and worktrees stay local.

On a fresh clone, run `cp -R examples/workspaces/. workspaces/` to install
the example configurations. Clone each project into
`workspaces/<workspace>/projects/`, then run `scripts/sync`.

Codex family names (`astra`, `sol`, `terra`, `luna`) select the highest visible
numeric version from `codex debug models`. The development workflow resolves them
at the start of each run using the selected provider. Run `scripts/sync` to
refresh workspace and project agents. Use a full ID such as `gpt-6.2-sol` to keep a specific version.

## Codex workspace instructions

Run `scripts/sync` to register the workspace hook in `$CODEX_HOME/hooks.json`
(default `~/.codex/hooks.json`). Review and trust the command with `/hooks` in
Codex. Sync preserves other hooks and leaves trust decisions to you.
`scripts/sync --check` checks registration without writing or testing trust.
If you move this repository, remove the old workspace hook before syncing again.

Sync accepts a custom timeout. For other changes to the registered command,
remove the previous entry, sync again and review the new command in Codex.

At session start, the hook uses Python 3.9 or later to load the current
workspace’s `AGENTS.md` for managed clones and registered worktrees, including
sessions started in subdirectories. Codex loads project instructions normally.
Other repositories receive no workspace guidance.

## Workspace discovery

Set `discovery: workspace` in the local workspace YAML. Run `scripts/sync`
to install common skills and agents at the workspace root and remove the
previous managed copies in checkouts. Project additions stay in that
project’s clone and worktrees. Workspaces without this setting keep the
checkout layout. Run sync after editing selections or changing agent
definitions. Editing the contents of a linked skill needs no sync.

For T3, run `scripts/provider-discovery` after registering projects and
`scripts/provider-discovery --check` to verify routing. The command reads
the local T3 project database, backs up settings under `.sync/provider-backups`
and binds project aliases to the existing accounts. It skips active
projects and defers changes to a shared alias while its workspace is busy.
Run again when active turns and unfinished workflows have finished.
MCP selection remains project-specific through `scripts/sync t3`.

The aliases inherit Codex and Claude settings, login, history and memory.
Job uses the existing Claude API and subscription launchers. Personal
workspaces use the default Claude profile. The Claude launchers live in
`.sync/launchers` and expect the original binaries in `~/.local/bin`.
For a terminal session inside a managed checkout, use the same options:

```sh
codex -c 'project_root_markers=["workspace.yml"]'
claude --add-dir /absolute/path/to/workspaces/explore
```

Codex uses the nearest workspace marker as its project boundary for
instructions and configuration too. Custom agents require project trust.
Claude’s additional directory grants access to the entire workspace.
Neither mechanism is a security sandbox. Global skills, plugins and
account-synced capabilities may still appear across workspaces.

## Local skills and agents

For immediate discovery, put native files under the workspace root.
Codex reads `.agents/skills/<name>/SKILL.md` and `.codex/agents/<name>.toml`.
Claude reads `.claude/skills/<name>/SKILL.md` and `.claude/agents/<name>.md`.
Start a fresh session after changing agents. Keep private files out of
the shared catalog and avoid names owned by sync.

For a skill shared by both providers, run either command from a managed
checkout with `AW` set to the absolute agent-workspaces path.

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
