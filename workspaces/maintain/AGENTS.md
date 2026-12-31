# Maintain

Own the change through verification. Preserve compatibility and ask about consequential product decisions. Open a PR when requested. Merge or deploy only with explicit approval.

- `course-platform` and `eli-coach-platform` are separate application repositories. Their infrastructure lives in `terraform-infra`. Check its runbook for deployment, configuration and secret contracts.

Project rules apply in each checkout. Planning and review depend on the task and selected workflow. Related clones live under `projects/` beside this file. Create a worktree only for a repository that needs edits.

## Installing skills

Use the current workspace provider’s native skill directory. For a skill
shared across Codex and Claude, use the enclosing agent-workspaces
repository’s `scripts/workspace-skills` from the current checkout. Use that
command for legacy sessions too. Keep installations inside this workspace.
