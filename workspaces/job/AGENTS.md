# Job

Respect team conventions, existing ticket scope and repository checks. Keep internal data in Job. Ask before changing shared contracts or publishing unless explicitly authorized.

- `frontend` consumes application services from `middletier`. Check both sides when response shapes change.
- `oracode` holds database changes. Check the owning service before changing a schema.
- The organization manages its own skills and tools. Leave those installations alone.

Project rules apply in each checkout. Planning and review depend on the task and selected workflow. Related clones live under `projects/` beside this file. Create a worktree only for a repository that needs edits.

## Installing skills and agents

Install shared skills from a managed checkout with the enclosing
agent-workspaces repository’s `scripts/workspace-skills` command. Pass a
local skill directory or `--` followed by the installer and its arguments.
Keep provider-specific skills and agents in the workspace’s native
discovery directories. Avoid account-wide installs.
