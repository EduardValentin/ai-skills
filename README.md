# Agent Workspaces

This repository holds reusable skills, specialist agents and T3 Code workflows.
Each workspace chooses which tools its projects share. Projects can add their own.

On a fresh clone, run `cp -R examples/workspaces workspaces`. Clone each project
into `workspaces/<workspace>/projects/`, then run `scripts/sync`.
Everything under `workspaces/` stays local.

Codex family names (`astra`, `sol`, `terra`, `luna`) select the highest visible
numeric version from `codex debug models`. The development workflow resolves them
at the start of each run using the selected provider. Run `scripts/sync` to
refresh project agents and `python3 scripts/sync_native_agents.py push` for
global agents. Use a full ID such as `gpt-6.2-sol` to keep a specific version.
