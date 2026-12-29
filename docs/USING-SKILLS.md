# Using The Skills

This repository contains portable Agent Skills. The open-source
[`skills` CLI](https://github.com/vercel-labs/skills) discovers every valid
`SKILL.md` in the repository and installs selected skills into a supported
agent's skill directory. `npx` downloads and runs that CLI; this repository
does not implement the installer.

## Requirements

- Node.js with `npx`
- Codex, Claude Code, or another Agent Skills-compatible client
- Any skill-specific requirement shown in its `compatibility` frontmatter

Review third-party skill contents before installation. Skills may instruct an
agent to execute bundled scripts or use external tools.

## Discover And Install

Inspect a skill's `compatibility` field before installing it, and prefer
selecting only the skills whose requirements the target machine meets.

List the available skills without installing them:

```bash
npx skills add EduardValentin/agent-workspaces --list
```

Install globally for Codex:

```bash
npx skills add EduardValentin/agent-workspaces -g -a codex
```

Install globally for Claude Code after confirming the Codex installation:

```bash
npx skills add EduardValentin/agent-workspaces -g -a claude-code
```

The group folders in `skills/` organize the source repository; they are not
installation bundles. Select one or more skills by name:

```bash
npx skills add EduardValentin/agent-workspaces \
  -g -a codex \
  --skill ticket-writing \
  --skill feature-work-planning
```

Use `--skill '*'` for a non-interactive all-skills selection. Without
`--skill`, the CLI presents its normal interactive selection flow.

## Frontend audit

After installing or updating `frontend-guidance`, run `npm ci` in its `scripts`
directory with Node.js 22 or newer. Run `npx playwright-core install chromium`
there or point `UX_AUDIT_BROWSER` at an existing Chromium executable.

From that directory, run `node audit.mjs <url-or-html-file>`. The defaults are
320 and 1440 pixels in light mode. Use `--viewports 375,1280`, `--themes light,dark`
and a CSS selector such as `--scope main` to choose the rendered states.
Use `--storage-state <private-file>` for Playwright authentication state.
Themes emulate color scheme preferences. Set any app-specific theme separately.

PASS means the selected checks ran without confirmed violations. FAIL means
a violation or execution error. The audit checks the main document and
excludes iframes. Automated checks cannot establish full accessibility.

## Update And Remove

Use the installer's standard commands:

```bash
npx skills update -g
npx skills remove <skill-name> -g -a codex
```

See the [`skills` CLI documentation](https://www.skills.sh/docs/cli) for its
current options and supported agents.

## Native Agents

Files under `agents/` are native Codex or Claude agent definitions, not Agent
Skills. The sync script reads `agents/manifest.yml` using Python 3.11+ and PyYAML.
Install the dependency once, then sync and verify the agents.

```bash
python3 -m pip install PyYAML==6.0.3
python3 scripts/sync_native_agents.py push
python3 scripts/sync_native_agents.py check
```

`push` writes each selected definition to both `~/.codex/agents/` and
`~/.claude/agents/`, then adds or updates its generated registration block in
`~/.codex/config.toml`. `check` is read-only and verifies all three locations.
Use command filters when only selected manifest agents should be synchronized.

The repository copy is canonical. Do not edit an installed skill or generated
agent copy because a later install or sync can replace it.

## Workspace Setup

Portable setup needs Git, Python 3.11+ and PyYAML. Clone the tooling
repository, then put each project in its own Git clone under the chosen
workspace. For example, from the tooling root:

```sh
python3 -m pip install PyYAML==6.0.3
git clone <repository-url> workspaces/maintain/projects/app
scripts/sync
scripts/sync --check
scripts/worktree create maintain app fix-status --base main
```

The new branch and checkout are named `fix-status`. The checkout lives at
`workspaces/maintain/worktrees/app/fix-status/`. Sync discovers linked
worktrees from each clone's Git registry and prepares the ones in this
layout. It links selected skills in `.agents/skills/` and `.claude/skills/`
and renders agents into `.codex/agents/` and `.claude/agents/`. Git's local
exclude file keeps generated paths out of status. Sync records ownership
under `.sync/` and preserves external, tracked or locally modified files.
Use the external installer for its own installations and company tools.

Review and trust the tooling checkout, the workspace and the project
before enabling agent discovery. Selected skills can run bundled scripts.
Project instructions stay under project control. For Codex and Claude to
read the same rules, commit project `AGENTS.md` and a relative
`CLAUDE.md` symlink to it. Git carries both into linked worktrees.
The workspace also has a `CLAUDE.md` symlink to its own `AGENTS.md`. A project
with only `AGENTS.md` is a Codex-compatible control and misses project
rules in the tested Claude Code version.

Worktree removal uses `lsof` for local activity checks. When a standalone
worktree is clean and all sessions are inactive, remove it with this command.
For a T3-managed project, use the T3 removal procedure below.

```sh
scripts/worktree remove maintain app fix-status --confirm-standalone-idle
```

## Workspace Selections

The repository ships generic Explore and Maintain examples. On a fresh
clone, run `cp -R examples/workspaces workspaces` from the repository root.
Skip this step if `workspaces/` already exists. Keep private selections,
knowledge and project names in the ignored `workspaces/` directory.
Each workspace uses a `workspace.yml` and shared guidance. Select skills by canonical
directory name, agents by manifest ID, and workflows by filename without
`.ts`. List the skills an agent preloads in the same effective selection.
A `projects` entry uses the clone directory name and adds to the workspace
defaults. The offline gate checks these declarations even when clones
are absent. Plugin availability is checked on the machine that uses them.

Define MCP servers under `mcps` at either level. Definitions for the same
server can add fields and must agree wherever both set the same field.
Keep credentials in environment or stored credential references, such as
`${API_TOKEN}` or `{stored: true}`.

### T3 project sync

Install the optional MCP Python SDK in the Python environment that runs sync.

```sh
python3 -m pip install 'mcp>=1.26,<2'
```

Use a T3 OAuth access token for the local MCP endpoint. Store it in a JSON
file outside Git with mode `0600`. Set `AI_SKILLS_T3_CONNECTION` to the file
path.

| Field | Value |
| --- | --- |
| `url` | The exact loopback MCP URL, such as `http://127.0.0.1:3773/mcp` |
| `environmentId` | The expected ID from `t3_environment_read` |
| `accessToken` | The OAuth access token from the approved T3 connection |
| `workflowReadToken` | A separate T3 bearer session with the `filesystem:read` scope, required for workflow sync |

Use the [T3 external MCP guide](https://github.com/pingdotgg/t3code/blob/v0.1.17/docs/user/outside-agents.md)
to authorize the connection. Project registration requires T3 write access.

Run `scripts/sync t3 --check` to inspect drift and `scripts/sync t3` to
apply changes. Both commands report portable and T3 results separately.
Check commands exit 0 when clean, 1 for drift and 2 on error.
T3 sync reuses projects by canonical clone path. T3 0.1.17 lacks
conditional MCP writes, so both modes report proposed override changes
by project, server name and action. Apply mode returns 1 for pending
manual changes and still registers projects and syncs workflows.

Use the project's MCP settings in T3 to review and apply the reported
changes. Sync preserves unmanaged servers and reports same-name
overrides as conflicts. It uses existing receipts in `.sync/t3/` to
identify previously managed overrides, and never claims ownership of
manual entries. An `enabled`-only selection can flag a desired toggle
for an inherited server. Use `${ENV_VAR}` references when declaring
credentials. T3's one-time `secretRef` values require a save from the
requesting thread.

Clones without a HEAD commit receive portable setup. They become eligible
for T3 registration, MCP drift checks and workflows after the first commit.
T3 sync installs the union of workflows selected by eligible clones.
Install `websockets>=15,<16` in the same Python environment for workflow
sync. Issue a scoped session on the server with `t3 auth session issue`
using `--scope filesystem:read`, and save its bearer token privately as
`workflowReadToken`. Sync reads the active directory over T3's WebSocket
API at the same loopback origin as MCP. This includes an override set
only on the server. Check and apply report an error if the server does
not return an accessible directory or reports single-file mode.

Use the running server's `T3CODE_HOME` if it differs from `~/.t3`. Run
`scripts/sync t3` once with the workflow read token to verify the directory,
even if no workflows are selected. This lets sync find an older custom
installation while T3 still watches its directory. If T3 already moved
away from a custom directory before sync tracked it, point the server
back to that directory for an authenticated cleanup.

Sync uses the server's current directory for selected workflows. It also
checks earlier recorded directories for definitions it can remove, keeping
files with unfinished runs in place. If a former directory has been deleted,
authenticated sync clears its recorded location. Keep the read token
available until the last managed workflow has been removed. Sync checks
ownership before replacing or removing files. Move an existing manually
installed `development.ts` to a backup outside the watched directory before
the first managed install. The managed file includes version 3 for
unfinished runs and uses version 4 for new runs.

For a managed development handoff, create the task checkout with
`scripts/worktree create <workspace> <project> <task> --base <base>` or reuse
an existing workspace worktree. Before gathering or planning, run
`scripts/worktree verify <workspace> <project> <task>` and pass the printed
absolute path as `checkout`. The path is under
`workspaces/<workspace>/worktrees/<project>/<task>`.

New development runs verify the checkout and registered project, the
project's workflow and role selections, and the selected roles' preloads.
Pass the provider instance ID and the Superpowers skills folder in the
workflow payload. The resolver lists enabled plugins through the primary
instance's Claude Code or Codex CLI and does the same for any separate
branch review instance. If an inventory cannot be verified,
for example when the instance has custom environment overrides, the run
stops before starting agents. Install and enable missing plugins in the
provider. Direct work remains available.

Register or reuse the T3 project at its clone path and select the
managed provider instance for its threads. To bind a new thread to an
existing Git-registered checkout, pass this `workspaceStrategy` on launch
with the absolute worktree path:

```json
{
  "type": "existing_worktree",
  "worktreePath": "/path/to/agent-workspaces/workspaces/maintain/worktrees/app/fix-status"
}
```

Pass a `modelSelection` when the project has no default model. Open the
checkouts needed for the task and authorize cross-project access
deliberately.

After settling the T3 thread and confirming any sessions outside the
configured T3 environment are inactive, run
`scripts/worktree remove maintain app fix-status --confirm-no-external-sessions`.
The command checks T3 activity and local Git state, moves the checkout to
a private staging directory, and checks its contents and activity again
before deletion. If a check fails after the move, the command restores
the original checkout. If retirement is interrupted, retry the same
command to recover the staged checkout or finish clearing its receipt.
Unavailable or incomplete T3 activity evidence blocks removal.

### Recovery

1. Restore the last known good `workspace.yml` selections. Review
   `scripts/sync --check`, then run `scripts/sync`. Check again for drift.
2. If the workspace uses T3, keep its connection and workflow read credentials
   available. Review `scripts/sync t3 --check`, run `scripts/sync t3`, then
   repeat the check. Compare project and thread inventories before and after.
   Review any reported MCP changes in the project's T3 settings and apply
   the intended changes manually.
3. For a workflow code rollback, restore the definition from the prior
   source revision and apply it through `scripts/sync t3`. Check that the
   restored source still defines every version used by unfinished runs.
   Preserve those versions in the rollback source or settle the affected
   runs before applying. When a workflow is deselected, sync retains its
   definition while runs are unfinished. After they settle, run sync again
   to complete removal.
4. Keep ownership receipts in place during recovery. If sync reports a
   conflict, compare the installed file or setting with its source and
   preserve any external changes before retrying.

Pilot one project and verify discovery, no-op sync and rollback before
expanding. Keep company-managed installations outside sync.

## Workspace Knowledge

Key the workspace's project index by clone directory name. A fictional
workspace could include this entry in its `AGENTS.md`.

> **parcel-api** owns shipment status events. See `knowledge/shipment-events.md`
> for the contract it shares with `parcel-worker`.

The fictional contract could say that `parcel-api` publishes
`shipment.status_changed` with `shipment_id` and `status`, and that consumers
must tolerate additional fields. Keep the contract in the workspace so both
projects can consult it.

From either `projects/parcel-api` or `worktrees/parcel-api/fix-status`, start
at the checkout root reported by `git rev-parse --show-toplevel`. Find its
enclosing workspace by locating the `workspace.yml` alongside the matching
`projects/` or `worktrees/` directory. Resolve `knowledge/shipment-events.md`
from that workspace root.

## Managed Workspace Compatibility

Discovery was tested on macOS with Codex CLI 0.180.0, Claude Code 2.1.358,
and T3 Code 0.1.17. The disposable workspace contained two Git repositories
and a linked worktree for each. All four checkouts had local links for the
same fixture skill and native agent. One repository served as an
`AGENTS.md`-only control. The other had both `AGENTS.md` and its own
`CLAUDE.md`.

### Terminal discovery

From a trusted managed clone or registered workspace worktree, launch Codex
with the workspace root override for that invocation.

```sh
codex -c 'project_root_markers=["workspace.yml"]'
```

Use the same override to inspect discovery locally.

```sh
codex debug prompt-input -c 'project_root_markers=["workspace.yml"]' probe-start
```

Use ordinary Codex launches for unrelated checkouts.

In all four checkouts, `codex debug prompt-input` with that override showed
one copy each of the workspace guidance and repository `AGENTS.md`, the
linked skill, and the linked agent's name. It showed no outer authoring
rules. Without the override, the repository rules and local entries were
still visible and workspace guidance was absent.

Claude's loopback API requests showed one copy of the workspace guidance
and listed both local entries in all four checkouts. Selecting the agent with
`--agent` also loaded its body. The workspace's `CLAUDE.md` linked to its
`AGENTS.md`. The repository with its own `CLAUDE.md` contributed that file
once. The `AGENTS.md`-only control contributed no repository rules, even after
the outer repository's `CLAUDE.md` was removed while the workspace link
remained. This compatibility failure leaves the tested `AGENTS.md`-only
layout unsupported for loading project rules in Claude Code.

On retest, a project `CLAUDE.md` symlink to its `AGENTS.md` loaded the
project rules once in both the clone and linked worktree. Claude included
the outer `CLAUDE.md` in managed sessions. That file directs agents to the
outer authoring rules only during agent-workspaces maintenance. The authoring
rules themselves stayed out of the managed prompts.

In a linked worktree outside the managed directories, Claude still listed
the clone's locally installed skill and agent. Workspace guidance was
absent there and in the unrelated independent repository.

### T3 Code discovery

- On a disposable loopback server, external MCP initialization required OAuth.
  An unauthenticated request and a host bearer from `t3 auth session issue`
  both returned HTTP 401. With a locally approved OAuth grant, the client
  listed and created a fixture project, then wrote and read back a
  project-scoped MCP entry. See the [T3 external MCP guide](https://github.com/pingdotgg/t3code/blob/v0.1.17/docs/user/outside-agents.md).
- T3 passed the Codex root override to the configured provider instance's
  probe process. Keep a single T3 environment and select a dedicated Codex
  provider instance for managed checkouts. Set its launch arguments to
  `-c 'project_root_markers=["workspace.yml"]'`. Select the ordinary instance
  for other projects. Its probe received no override. Project-level narrowing
  within a shared provider instance remains unverified.
- With Workflows enabled, T3 discovered and completed a code-only fixture
  from `<base-dir>/workflows/` under an explicit `--base-dir`. See the
  [T3 workflow guide](https://github.com/pingdotgg/t3code/blob/v0.1.17/docs/user/workflows.md).

- An authenticated T3 0.1.17 baseline used gpt-6-luna for a parent and
  shared child in a disposable project registered at a linked worktree.
  Both identified the checkout, repository rules and a local fixture
  skill. Neither reported the parent workspace guidance or the local
  agent name. A second authenticated test used `scripts/sync` and
  `scripts/worktree create` at revision `6086d4b`. Both Luna sessions
  found the project-only skill and repository rules. Neither reported
  the workspace guidance or selected agent. Both tests used default
  launch settings. Discovery with the managed root override still needs
  verification in T3.

## Next Steps

- Read [Creating skills](CREATING-SKILLS.md) to add or change a skill.
