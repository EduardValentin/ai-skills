# Job

Respect team conventions, existing ticket scope and repository checks. Keep internal data in Job. Ask before changing shared contracts or publishing unless explicitly authorized.

- `frontend` consumes application services from `middletier`. Check both sides when response shapes change.
- `oracode` holds database changes. Check the owning service before changing a schema.
- The organization manages its own skills and tools. Leave those installations alone.

Project rules apply in each checkout. Planning and review depend on the task and selected workflow. Related clones live under `projects/` beside this file. Create a worktree only for a repository that needs edits.

## Installing skills

Use the current workspace provider’s native skill directory. For a skill
shared across Codex and Claude, use the enclosing agent-workspaces
repository’s `scripts/workspace-skills` from the current checkout. Use that
command for legacy sessions too. Keep installations inside this workspace.
