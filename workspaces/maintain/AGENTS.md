# Maintain

Own the change through verification. Preserve compatibility and ask about consequential product decisions. Open a PR when requested. Merge or deploy only with explicit approval.

- `course-platform` and `eli-coach-platform` are separate application repositories. Their infrastructure lives in `terraform-infra`. Check its runbook for deployment, configuration and secret contracts.

Project rules apply in each checkout. Planning and review depend on the task and selected workflow. Related clones live under `projects/` beside this file. Create a worktree only for a repository that needs edits.

## Installing skills and agents

Install shared skills from a managed checkout with the enclosing
agent-workspaces repository’s `scripts/workspace-skills` command. Pass a
local skill directory or `--` followed by the installer and its arguments.
Keep provider-specific skills and agents in the workspace’s native
discovery directories. Avoid account-wide installs.
