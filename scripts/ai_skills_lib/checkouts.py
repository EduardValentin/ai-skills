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
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .install import Change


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


def has_head_commit(clone: Path) -> bool:
    return bool(git(clone, "rev-parse", "--verify", "HEAD^{commit}", check=False))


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


def clone_registrations(clone: Path) -> list[Path]:
    if not real_directory(clone) or git(
        clone, "rev-parse", "--show-toplevel", check=False
    ) != str(clone):
        return []
    registered = registered_checkouts(clone)
    return registered if registered and registered[0] == clone else []


def is_linked_checkout(checkout: Path, common_dir: Path) -> bool:
    return (
        real_directory(checkout)
        and git(checkout, "rev-parse", "--show-toplevel", check=False) == str(checkout)
        and git_path(checkout, "--git-common-dir") == common_dir
        and has_worktree_backlink(checkout)
    )


def is_workspace_checkout(workspace: Path, checkout: Path) -> bool:
    if not checkout.is_relative_to(workspace):
        return False
    parts = checkout.relative_to(workspace).parts
    if not ((len(parts) == 2 and parts[0] == "projects")
            or (len(parts) == 3 and parts[0] == "worktrees")):
        return False
    clone = workspace / "projects" / parts[1]

    if not real_directory(clone.parent):
        return False
    registered = clone_registrations(clone)
    if checkout == clone:
        return bool(registered)

    worktrees = workspace / "worktrees"
    return (
        checkout in registered[1:]
        and real_directory(worktrees)
        and real_directory(checkout.parent)
        and is_linked_checkout(checkout, git_path(clone, "--git-common-dir"))
    )


def discover_checkouts(workspace: Path) -> dict[str, ProjectCheckouts]:
    workspace = workspace.resolve()
    projects = workspace / "projects"
    if not real_directory(projects):
        return {}

    discovered = {}
    worktrees = workspace / "worktrees"
    for clone in sorted(projects.iterdir()):
        registered = clone_registrations(clone)
        if not registered:
            continue

        parent = worktrees / clone.name
        linked = ()
        if real_directory(worktrees) and real_directory(parent):
            common_dir = git_path(clone, "--git-common-dir")
            linked = tuple(
                path for path in sorted(registered[1:])
                if path.parent == parent and is_linked_checkout(path, common_dir)
            )
        discovered[clone.name] = ProjectCheckouts(
            clone, linked, git_path(clone, "--git-path", "info/exclude")
        )
    return discovered


def create_checkout(root: Path, workspace: Path, project: ProjectCheckouts,
                    task: Path, base: str) -> None:
    from scripts.sync_native_agents import load_agents

    from .install import apply_install, compare_install, read_entry
    from .workspace import plan_project, skill_catalog, validated_workspace

    if read_entry(removal_marker(root, task)) is not None:
        raise ValueError(f"worktree removal is pending for {task}; retry removal first")
    if os.path.lexists(task) or task in registered_checkouts(project.clone):
        raise ValueError(f"worktree path is occupied: {task}")
    commit = git(project.clone, "rev-parse", "--verify", "--end-of-options",
                 f"{base}^{{commit}}", check=False)
    if not commit:
        raise ValueError(f"base does not resolve to a commit in {project.clone}: {base!r}")
    git(project.clone, "check-ref-format", "--branch", task.name)
    if git(project.clone, "show-ref", "--verify", f"refs/heads/{task.name}", check=False):
        raise ValueError(f"branch already exists in {project.clone}: {task.name}")

    skills = skill_catalog(root)
    agents = load_agents()
    config = validated_workspace(workspace / "workspace.yml", agents, skills)

    task.parent.mkdir(parents=True, exist_ok=True)
    try:
        git(project.clone, "worktree", "add", "-b", task.name, "--", str(task), commit)
        discovered = discover_checkouts(workspace).get(project.clone.name)
        if discovered is None or task not in discovered.worktrees:
            raise ValueError("the new checkout could not be verified")
        plans = plan_project(config, project.clone.name, discovered, skills,
                             {agent.agent_id: agent for agent in agents})
        apply_install(root, compare_install(root, {project.exclude: plans}))
    except (OSError, ValueError, subprocess.CalledProcessError, KeyboardInterrupt) as error:
        detail = "interrupted" if isinstance(error, KeyboardInterrupt) else str(error)
        raise ValueError(f"checkout setup failed at {task}: {detail}") from error
    print(task)


T3Call = Callable[[str, dict], dict]


def t3_records(call: T3Call, method: str, field: str, id_field: str,
               *, count_field: str | None = None, **filters):
    cursor = None
    cursors = set()
    seen = set()
    total = None
    while True:
        args = filters if cursor is None else {**filters, "cursor": cursor}
        response = call(method, args)
        if count_field is not None:
            count = response[count_field]
            if type(count) is not int or count < 0 or (total is not None and count != total):
                raise ValueError("inconsistent T3 list count")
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
                raise ValueError("incomplete T3 list")
            return
        if type(cursor) is not int or cursor < 0 or cursor in cursors:
            raise ValueError("invalid T3 pagination")
        cursors.add(cursor)


def canonical_t3_path(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        raise ValueError("T3 path must be absolute")
    return path.resolve()


def has_unsettled_t3_thread(call: T3Call, clone: Path, *checkouts: Path) -> bool:
    active_statuses = {"preparing", "queued", "starting", "running", "waiting"}
    for project in t3_records(call, "t3_project_list", "projects", "id"):
        project_root = canonical_t3_path(project["workspaceRoot"])
        if project_root not in {clone, *checkouts}:
            continue
        project_id = project["id"]
        threads = t3_records(call, "t3_thread_list", "threads", "threadId", count_field="total",
                             projectId=project_id, includeSubagents=True)
        for listed in threads:
            thread_id = listed["threadId"]
            if listed["projectId"] != project_id:
                raise ValueError("unverified T3 thread")
            detail = call("t3_thread_read", {"threadId": thread_id, "beforePosition": 0,
                                             "limit": 1, "runLimit": 1})["thread"]
            if (detail["threadId"] != thread_id or detail["projectId"] != project_id
                    or type(detail["settled"]) is not bool or not isinstance(detail["status"], str)):
                raise ValueError("unverified T3 thread detail")
            path = detail["worktreePath"]
            thread_checkout = project_root if path is None else canonical_t3_path(path)
            if thread_checkout in checkouts and (
                not detail["settled"] or detail["status"] in active_statuses
                or detail.get("activeRunId") is not None or detail.get("pendingBackgroundTasks")
            ):
                return True
    return False


def check_t3_activity(call: T3Call, clone: Path, checkout: Path, *aliases: Path) -> None:
    try:
        active = has_unsettled_t3_thread(call, clone, checkout, *aliases)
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
    check_git_idle(checkout)


def check_git_idle(checkout: Path) -> None:
    git_dir = git_path(checkout, "--git-dir")
    if os.path.lexists(git_dir / "locked") or os.path.lexists(git_dir / "index.lock"):
        raise ValueError(f"worktree is locked: {checkout}")
    operations = ("rebase-merge", "rebase-apply", "sequencer", "MERGE_HEAD",
                  "CHERRY_PICK_HEAD", "REVERT_HEAD", "BISECT_START")
    if any(os.path.lexists(git_dir / state) for state in operations):
        raise ValueError(f"worktree has an unfinished Git operation: {checkout}")


def removal_marker(root: Path, task: Path) -> Path:
    from .install import installation_directory

    workspace, _, project, slug = task.relative_to(root / "workspaces").parts
    return installation_directory(root, f".sync/worktree-removals/{workspace}/{project}") / slug


def finish_checkout_removal(root: Path, task: Path, changes: list[Change]) -> None:
    from .install import apply_install

    try:
        apply_install(root, changes)
    except (OSError, ValueError, KeyboardInterrupt) as error:
        detail = "interrupted" if isinstance(error, KeyboardInterrupt) else str(error)
        raise ValueError(f"worktree removed at {task}; retry removal to retire its receipt: {detail}") from error


def restore_checkout(clone: Path, task: Path, retired: Path) -> None:
    if retired not in registered_checkouts(clone) or not is_linked_checkout(
        retired, git_path(clone, "--git-common-dir")
    ):
        raise ValueError(f"staged worktree needs manual recovery at {retired}")
    try:
        git(clone, "worktree", "move", "--", str(retired), str(task))
    except subprocess.CalledProcessError:
        raise ValueError(f"could not restore worktree to {task}; recover it at {retired}") from None


def check_checkout_contents(checkout: Path, owned: set[str]) -> None:
    index = git(checkout, "ls-files", "-v", "-z")
    if any(entry[0] == "S" or entry[0].islower() for entry in index.split("\0") if entry):
        raise ValueError(f"worktree has hidden index entries: {checkout}")
    entries = git(checkout, "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false",
                  "status", "--porcelain=v1", "--ignored", "--untracked-files=all",
                  "--ignore-submodules=none", "-z")
    for entry in filter(None, entries.split("\0")):
        if not entry.startswith("!! "):
            raise ValueError(f"worktree has outstanding changes: {checkout}")
        if entry[3:] not in owned:
            raise ValueError(f"worktree contains an ignored user file: {checkout / entry[3:]}")


def remove_checkout(root: Path, workspace: Path, project: ProjectCheckouts, task: Path,
                    call_t3: T3Call | None, confirmation: str | None) -> None:
    from .install import Change, apply_install, installation_directory, plan_checkout_removal, read_entry
    from .t3 import CONNECTION_FILE, T3Error, with_client

    marker = removal_marker(root, task)
    marker_content = b"ai-skills worktree removal\n"
    pending = read_entry(marker)
    staging = task.with_name(f".retiring-{task.name}")
    retired = staging / task.name
    if pending is not None:
        if pending.content != marker_content:
            raise ValueError(f"invalid pending worktree removal: {marker}")
        if os.path.lexists(staging):
            installation_directory(task.parent, staging.name)
            info = staging.stat()
            if info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise ValueError(f"worktree retirement directory is not private: {staging}")
            if os.path.lexists(retired):
                restore_checkout(project.clone, task, retired)
                project = discover_checkouts(workspace)[project.clone.name]
            staging.rmdir()
        if not os.path.lexists(task) and task not in registered_checkouts(project.clone):
            _, receipt_changes = plan_checkout_removal(root, task, removed=True)
            finish_checkout_removal(root, task, [*receipt_changes, Change(marker, pending, None)])
            return
    elif os.path.lexists(staging):
        raise ValueError(f"worktree retirement path is occupied: {staging}")

    check_removable(project, task)
    if call_t3 is not None:
        check_t3_activity(call_t3, project.clone, task)
    uses_t3 = call_t3 is not None or CONNECTION_FILE in os.environ
    required = "external" if uses_t3 else "standalone"
    if confirmation != required:
        flag = "--confirm-no-external-sessions" if uses_t3 else "--confirm-standalone-idle"
        raise ValueError(f"removal requires operator confirmation with {flag}")

    def check_activity(local_path: Path, *, check_remote: bool = True) -> None:
        check_local_activity(local_path)
        if not check_remote:
            return

        def check_remote_activity(call: T3Call) -> None:
            check_t3_activity(call, project.clone, task, local_path)

        if call_t3 is not None:
            check_remote_activity(call_t3)
        elif uses_t3:
            try:
                with_client(root, lambda _environment, call: check_remote_activity(call))
            except T3Error:
                raise ValueError(f"T3 activity is unknown for {task}") from None

    check_activity(task, check_remote=call_t3 is None)

    current = discover_checkouts(workspace).get(project.clone.name)
    if current is None or current.clone != project.clone:
        raise ValueError(f"project clone could not be verified: {project.clone}")
    check_removable(current, task)
    generated, receipt_changes = plan_checkout_removal(root, task)
    owned = {change.path.relative_to(task).as_posix() for change in generated}
    check_checkout_contents(task, owned)
    if pending is None:
        # Keep recovery evidence before Git can remove the checkout.
        apply_install(root, [Change(marker, None, marker_content)])
        pending = read_entry(marker)
        if pending is None or pending.content != marker_content:
            raise ValueError(f"could not verify pending worktree removal: {marker}")
    check_activity(task)
    check_removable(current, task)
    staging.mkdir(mode=0o700)
    try:
        git(project.clone, "worktree", "move", "--", str(task), str(retired))
        if not is_linked_checkout(retired, git_path(project.clone, "--git-common-dir")):
            raise ValueError(f"staged worktree could not be verified: {retired}")
        check_activity(retired)
        check_checkout_contents(retired, owned)
        for change in generated:
            path = retired / change.path.relative_to(task)
            installation_directory(retired, str(path.parent.relative_to(retired)))
            if read_entry(path) != change.before:
                raise ValueError(f"generated files changed during removal checks: {retired}")
        check_git_idle(retired)
        check_activity(retired)
        git(project.clone, "worktree", "remove", "--", str(retired))
    finally:
        if os.path.lexists(retired):
            restore_checkout(project.clone, task, retired)
        staging.rmdir()
    finish_checkout_removal(root, task, [*receipt_changes, Change(marker, pending, None)])


def worktree_main(argv: list[str] | None = None, *, call_t3: T3Call | None = None) -> int:
    from scripts.sync_native_agents import repo_root

    from .install import installation_directory
    from .workspace import validate_project_name

    parser = argparse.ArgumentParser(prog="scripts/worktree")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create", help="Create and prepare a workspace checkout.")
    remove = commands.add_parser("remove", allow_abbrev=False, help="Remove a verified inactive checkout.")
    verify = commands.add_parser("verify", help="Print the path of a registered workspace checkout.")
    for command in (create, remove, verify):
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
            fcntl.flock(lock, fcntl.LOCK_SH if args.command == "verify" else fcntl.LOCK_EX)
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
            elif args.command == "verify":
                if task not in project.worktrees:
                    raise ValueError(f"path is not a registered workspace worktree: {task}")
                print(task)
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
