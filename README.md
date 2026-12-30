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
refresh project agents and `python3 scripts/sync_native_agents.py push` for
global agents. Use a full ID such as `gpt-6.2-sol` to keep a specific version.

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
