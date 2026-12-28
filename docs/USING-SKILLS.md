# Using The Skills

This repository publishes portable Agent Skills. The open-source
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
npx skills add EduardValentin/ai-skills --list
```

Install globally for Codex:

```bash
npx skills add EduardValentin/ai-skills -g -a codex
```

Install globally for Claude Code after confirming the Codex installation:

```bash
npx skills add EduardValentin/ai-skills -g -a claude-code
```

The group folders in `skills/` organize the source repository; they are not
installation bundles. Select one or more skills by name:

```bash
npx skills add EduardValentin/ai-skills \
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

## Workspace Selections

`workspaces/explore/`, `workspaces/maintain/`, and `workspaces/job/` each
have a `workspace.yml` and shared guidance. Select skills by canonical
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
to authorize the connection. Applying project or MCP changes requires T3
write access.

Run `scripts/sync t3 --check` to inspect drift and `scripts/sync t3` to
apply changes. Both commands report portable and T3 results separately.
T3 sync reuses projects by canonical checkout path and manages only
project overrides it has recorded in `.sync/t3/`. An `enabled`-only
selection can switch an inherited server for one project. Use
`${ENV_VAR}` references when declaring a new MCP override. T3's one-time
`secretRef` values require a save from the requesting thread.

T3 sync also installs the union of workflows selected by discovered clones.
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

New development runs verify the checkout and registered project, the
project's workflow and role selections, and the selected roles' preloads.
Pass the provider instance ID and the Superpowers skills folder in the
workflow payload. The resolver lists enabled plugins through the primary
instance's Claude Code or Codex CLI and does the same for any separate
branch review instance. If an inventory cannot be verified,
for example when the instance has custom environment overrides, the run
stops before starting agents. Install and enable missing plugins in the
provider. Direct work remains available.

With a configured connection, worktree removal requires
`--confirm-no-external-sessions` and verifies activity through T3 before
running the local removal checks.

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
outer authoring rules only during ai-skills maintenance. The authoring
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

The pilot still needs to verify discovery in a linked-worktree child
session and observe direct task behavior in a disposable project on an
authenticated T3 installation. The terminal probes verify which
instructions reach the model input. Keep portable workspace sync
independent of the T3 integration.

## Next Steps

- Read [Creating skills](CREATING-SKILLS.md) to add or change a skill.
