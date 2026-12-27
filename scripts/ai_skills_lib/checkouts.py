"""Discover clones and their workspace-local Git worktrees."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ProjectCheckouts:
    clone: Path
    worktrees: tuple[Path, ...]
    exclude: Path


def git(path: Path, *args: str, check: bool = True) -> str:
    result = subprocess.run(
        ["git", "-C", str(path), *args],
        capture_output=True,
        check=check,
    )
    return os.fsdecode(result.stdout).removesuffix("\n") if result.returncode == 0 else ""


def real_directory(path: Path) -> bool:
    return not path.is_symlink() and path.is_dir()


def git_path(checkout: Path, *args: str) -> Path:
    return Path(git(checkout, "rev-parse", "--path-format=absolute", *args))


def has_worktree_backlink(checkout: Path) -> bool:
    git_dir = git_path(checkout, "--git-dir")
    try:
        backlink = os.fsdecode((git_dir / "gitdir").read_bytes()).removesuffix("\n")
    except OSError:
        return False
    return Path(os.path.abspath(git_dir / backlink)) == checkout / ".git"


def registered_checkouts(clone: Path) -> list[Path]:
    records = git(clone, "worktree", "list", "--porcelain", "-z").split("\0\0")
    return [
        Path(record.split("\0", 1)[0].removeprefix("worktree "))
        for record in records
        if record.startswith("worktree ")
    ]


def discover_checkouts(workspace: Path) -> dict[str, ProjectCheckouts]:
    workspace = workspace.resolve()
    projects = workspace / "projects"
    if not real_directory(projects):
        return {}

    discovered = {}
    worktrees = workspace / "worktrees"
    for clone in sorted(projects.iterdir()):
        if not real_directory(clone) or git(
            clone, "rev-parse", "--show-toplevel", check=False
        ) != str(clone):
            continue
        registered = registered_checkouts(clone)
        if not registered or registered[0] != clone:
            continue

        parent = worktrees / clone.name
        linked = ()
        if real_directory(worktrees) and real_directory(parent):
            common_dir = git_path(clone, "--git-common-dir")
            linked = tuple(
                path for path in sorted(registered[1:])
                if path.parent == parent
                and real_directory(path)
                and git(path, "rev-parse", "--show-toplevel", check=False) == str(path)
                and git_path(path, "--git-common-dir") == common_dir
                and has_worktree_backlink(path)
            )
        discovered[clone.name] = ProjectCheckouts(
            clone, linked, git_path(clone, "--git-path", "info/exclude")
        )
    return discovered
