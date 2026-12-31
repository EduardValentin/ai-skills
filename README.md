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

## Workspace provider homes

Run `scripts/provider-homes` after adding projects to local T3. The command
reads T3’s project database in read-only mode, backs up changed settings
under `.sync/provider-backups/`, and sets per-project provider choices.
Run `scripts/provider-homes --check` to check the bindings. Both commands
skip projects with active turns or unfinished workflows. Run again after
those finish. Existing threads keep their original provider identifiers.

Each workspace has its own `.codex`, `.claude` and `.agents/skills`.
Job also has `.claude-api`. Each launcher under `.providers/<name>/launch`
sets a private HOME and the provider directories. Use those launchers for
terminal sessions. Normal system commands outside T3 still use their
original profiles. These directories are private, ignored by Git and
contain account data. Never publish or copy them between workspaces.

The setup uses the local Codex and Claude executables in `~/.local/bin`
and the existing T3 Job subscription and API profiles. New profiles inherit
initial settings. Codex links the existing login file. Claude subscriptions
require sign-in for each new directory on macOS. Job API uses its existing
key helper. Review hook trust in each new profile. T3 retains its central
history. Native transcripts stay with the profile that created them.

## Installing a skill in one workspace

Native installs in a scoped T3 provider use that workspace’s home. To
share a skill across providers from a managed checkout or worktree, use the repository’s
`scripts/workspace-skills` command. It detects the workspace from the current
directory. For example, with `AW` set to the absolute agent-workspaces path:

```sh
"$AW/scripts/workspace-skills" /absolute/path/to/my-skill
"$AW/scripts/workspace-skills" -- npx skills add owner/repo --skill my-skill -g -a codex claude-code -y
```

These are alternative ways to install a standalone skill. The second runs
the installer with a temporary home inside the workspace. Its default
`.agents/skills`, `.codex/skills` and `.claude/skills` outputs are collected
before the temporary home is removed. Use absolute paths for input files
and executables outside PATH. Installers that need personal config or
credentials from your home may require a local download first.

The command stores self-contained directories under
`workspaces/<workspace>/skills/<name>/` and links them into that workspace’s
clones and worktrees for Codex and Claude. No YAML edit is needed. The
directories are private and ignored by Git. Names must be unique within
the workspace and cannot shadow the shared catalog. To remove a skill,
move its directory outside the workspace and run `scripts/sync`.

Run `scripts/workspace-skills --check` to detect global standalone skills.
The command scopes installer paths, not access permissions. Use trusted
installers. Commands that hard-code system paths and account-synced plugins can
bypass workspace scope. Run the global audit from a regular login shell.
