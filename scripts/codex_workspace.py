"""Supply the enclosing workspace's guidance to Codex at session start."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT))

from scripts.ai_skills_lib.checkouts import git, is_workspace_checkout


def workspace_for(cwd: Path, root: Path = ROOT) -> Path | None:
    cwd = cwd.resolve()
    workspaces = root / "workspaces"
    if not cwd.is_relative_to(workspaces):
        return None
    parts = cwd.relative_to(workspaces).parts
    if len(parts) < 3 or parts[1] not in {"projects", "worktrees"}:
        return None
    workspace = workspaces / parts[0]
    if not (workspace / "workspace.yml").is_file():
        return None
    checkout = git(cwd, "rev-parse", "--show-toplevel", check=False)
    if checkout and is_workspace_checkout(workspace, Path(checkout)):
        return workspace
    return None


def main():
    workspace = workspace_for(Path(json.load(sys.stdin)["cwd"]))
    if workspace is None:
        return
    path = workspace / "AGENTS.md"
    if path.is_symlink() or not path.is_file():
        return
    guidance = path.read_text(encoding="utf-8").strip()
    if guidance:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": f"Workspace instructions from {path}. More specific project instructions take precedence.\n\n{guidance}",
        }}))


if __name__ == "__main__":
    main()
