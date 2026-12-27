"""Discover clones and their workspace-local Git worktrees."""

from __future__ import annotations

import argparse
import fcntl
import os
import subprocess
import sys
from collections.abc import Callable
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


def create_checkout(root: Path, workspace: Path, project: ProjectCheckouts,
                    task: Path, base: str) -> None:
    from scripts.sync_native_agents import load_agents

    from .install import apply_install, compare_install
    from .workspace import plan_project, skill_catalog, validated_workspace

    if os.path.lexists(task) or task in registered_checkouts(project.clone):
        raise ValueError(f"worktree path is occupied: {task}")
    commit = git(project.clone, "rev-parse", "--verify", "--end-of-options",
                 f"{base}^{{commit}}", check=False)
    if not commit:
        raise ValueError(f"base does not resolve to a commit in {project.clone}: {base!r}")
    git(project.clone, "check-ref-format", "--branch", task.name)
    if git(project.clone, "show-ref", "--verify", f"refs/heads/{task.name}", check=False):
        raise ValueError(f"branch already exists in {project.clone}: {task.name}")

    task.parent.mkdir(parents=True, exist_ok=True)
    try:
        git(project.clone, "worktree", "add", "-b", task.name, "--", str(task), commit)
        discovered = discover_checkouts(workspace).get(project.clone.name)
        if discovered is None or task not in discovered.worktrees:
            raise ValueError("the new checkout could not be verified")
        skills = skill_catalog(root)
        agents = load_agents()
        config = validated_workspace(workspace / "workspace.yml", agents, skills)
        plans = plan_project(config, project.clone.name, discovered, skills,
                             {agent.agent_id: agent for agent in agents})
        apply_install(root, compare_install(root, {project.exclude: plans}))
    except (OSError, ValueError, subprocess.CalledProcessError, KeyboardInterrupt) as error:
        detail = "interrupted" if isinstance(error, KeyboardInterrupt) else str(error)
        raise ValueError(f"checkout setup failed at {task}: {detail}") from error
    print(task)


T3Call = Callable[[str, dict], dict]


def t3_records(call: T3Call, method: str, field: str, id_field: str, **filters):
    cursor = None
    cursors = set()
    seen = set()
    total = None
    while True:
        args = filters if cursor is None else {**filters, "cursor": cursor}
        response = call(method, args)
        if field == "threads":
            count = response["total"]
            if type(count) is not int or count < 0 or (total is not None and count != total):
                raise ValueError("inconsistent T3 thread count")
            total = count
        records = response[field]
        if not isinstance(records, list):
            raise ValueError("invalid T3 page")
        for record in records:
            identity = record[id_field]
            if not isinstance(identity, str) or not identity or identity in seen:
                raise ValueError("missing or repeated T3 record")
            seen.add(identity)
            yield record
        cursor = response["nextCursor"]
        if cursor is None:
            if total is not None and total != len(seen):
                raise ValueError("incomplete T3 thread list")
            return
        if type(cursor) is not int or cursor < 0 or cursor in cursors:
            raise ValueError("invalid T3 pagination")
        cursors.add(cursor)


def canonical_t3_path(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        raise ValueError("T3 path must be absolute")
    return path.resolve()


def has_unsettled_t3_thread(call: T3Call, clone: Path, checkout: Path) -> bool:
    for project in t3_records(call, "t3_project_list", "projects", "id"):
        if canonical_t3_path(project["workspaceRoot"]) != clone:
            continue
        threads = t3_records(call, "t3_thread_list", "threads", "threadId",
                             projectId=project["id"], includeSubagents=True)
        for summary in threads:
            thread_id = summary["threadId"]
            thread = call("t3_thread_read", {"threadId": thread_id, "limit": 1})["thread"]
            if thread["threadId"] != thread_id or thread["projectId"] != project["id"]:
                raise ValueError("unverified T3 thread")
            path = thread["worktreePath"]
            if path is None or canonical_t3_path(path) != checkout:
                continue
            settled = thread["settled"]
            if type(settled) is not bool:
                raise ValueError("unknown T3 settlement")
            if not settled or thread["activeRunId"] is not None or thread.get("pendingBackgroundTasks"):
                return True
    return False


def check_t3_activity(call: T3Call, clone: Path, checkout: Path) -> None:
    try:
        active = has_unsettled_t3_thread(call, clone, checkout)
    except Exception:
        raise ValueError(f"T3 activity is unknown for {checkout}") from None
    if active:
        raise ValueError(f"an active T3 session is using {checkout}")


def check_local_activity(checkout: Path) -> None:
    try:
        result = subprocess.run(["lsof", "-F", "p", "+D", str(checkout)],
                                capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        raise ValueError(f"local activity is unknown for {checkout}") from None
    if result.stdout and result.returncode == 0:
        raise ValueError(f"local activity detected in {checkout}")
    if result.returncode != 1 or result.stderr or result.stdout:
        raise ValueError(f"local activity is unknown for {checkout}")


def check_removable(project: ProjectCheckouts, checkout: Path) -> None:
    if checkout not in project.worktrees:
        raise ValueError(f"path is not a registered workspace worktree: {checkout}")
    git_dir = git_path(checkout, "--git-dir")
    if os.path.lexists(git_dir / "locked") or os.path.lexists(git_dir / "index.lock"):
        raise ValueError(f"worktree is locked: {checkout}")


def remove_checkout(root: Path, workspace: Path, project: ProjectCheckouts, task: Path,
                    call_t3: T3Call | None, confirmation: str | None) -> None:
    from .install import apply_install, plan_checkout_removal, read_entry

    check_removable(project, task)
    if call_t3 is not None:
        check_t3_activity(call_t3, project.clone, task)
    required = "external" if call_t3 is not None else "standalone"
    if confirmation != required:
        flag = "--confirm-no-external-sessions" if call_t3 is not None else "--confirm-standalone-idle"
        raise ValueError(f"removal requires operator confirmation with {flag}")
    check_local_activity(task)

    current = discover_checkouts(workspace).get(project.clone.name)
    if current is None or current.clone != project.clone:
        raise ValueError(f"project clone could not be verified: {project.clone}")
    check_removable(current, task)
    generated, receipt_changes = plan_checkout_removal(root, task)
    owned = {change.path.relative_to(task).as_posix() for change in generated}
    index = git(task, "ls-files", "-v", "-z")
    if any(entry[0] == "S" or entry[0].islower() for entry in index.split("\0") if entry):
        raise ValueError(f"worktree has hidden index entries: {task}")
    entries = git(task, "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false",
                  "status", "--porcelain=v1", "--ignored", "--untracked-files=all",
                  "--ignore-submodules=none", "-z")
    for entry in filter(None, entries.split("\0")):
        if not entry.startswith("!! "):
            raise ValueError(f"worktree has outstanding changes: {task}")
        if entry[3:] not in owned:
            raise ValueError(f"worktree contains an ignored user file: {task / entry[3:]}")
    if any(read_entry(change.path) != change.before for change in generated):
        raise ValueError(f"generated files changed during removal checks: {task}")

    git(project.clone, "worktree", "remove", "--", str(task))
    apply_install(root, receipt_changes)


def worktree_main(argv: list[str] | None = None, *, call_t3: T3Call | None = None) -> int:
    from scripts.sync_native_agents import repo_root

    from .install import installation_directory
    from .workspace import validate_project_name

    parser = argparse.ArgumentParser(prog="scripts/worktree")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create", help="Create and prepare a workspace checkout.")
    remove = commands.add_parser("remove", allow_abbrev=False, help="Remove a verified inactive checkout.")
    for command in (create, remove):
        command.add_argument("workspace")
        command.add_argument("project")
        command.add_argument("task")
    create.add_argument("--base", required=True)
    confirm = remove.add_mutually_exclusive_group()
    confirm.add_argument("--confirm-standalone-idle", dest="confirmation",
                         action="store_const", const="standalone",
                         help="Confirm the project is outside T3 and all sessions are inactive.")
    confirm.add_argument("--confirm-no-external-sessions", dest="confirmation",
                         action="store_const", const="external",
                         help="Confirm all sessions outside the configured T3 environment are inactive.")
    args = parser.parse_args(argv)
    try:
        for name in (args.workspace, args.project, args.task):
            validate_project_name(name)
        root = repo_root()
        lock = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            workspace = installation_directory(root, f"workspaces/{args.workspace}")
            if not (workspace / "workspace.yml").is_file():
                raise ValueError(f"workspace configuration is missing: {workspace}")
            parent = installation_directory(workspace, f"worktrees/{args.project}")
            project = discover_checkouts(workspace).get(args.project)
            if project is None:
                raise ValueError(f"project clone could not be verified: {args.project}")
            task = parent / args.task
            if args.command == "create":
                create_checkout(root, workspace, project, task, args.base)
            else:
                remove_checkout(root, workspace, project, task, call_t3, args.confirmation)
        finally:
            os.close(lock)
    except subprocess.CalledProcessError as error:
        print(os.fsdecode(error.stderr).strip() or str(error), file=sys.stderr)
        return 2
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Worktree operation interrupted", file=sys.stderr)
        return 2
    return 0
