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

## Next Steps

- Read [Creating skills](CREATING-SKILLS.md) to add or change a skill.
