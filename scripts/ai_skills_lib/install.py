"""Plan and apply checkout-local native installations and their Git exclusions."""

from __future__ import annotations

import ctypes
import errno
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from scripts.sync_native_agents import NativeAgent, render_claude, render_codex

from .checkouts import git, git_path, has_worktree_backlink, real_directory, registered_checkouts


@dataclass(frozen=True)
class NativeInstall:
    links: dict[Path, Path]
    files: dict[Path, str]


def installation_directory(checkout: Path, relative: str) -> Path:
    path = checkout
    for part in Path(relative).parts:
        path /= part
        if path.is_symlink():
            raise ValueError(f"installation directory is a symlink: {path}")
        if path.exists() and not path.is_dir():
            raise ValueError(f"installation parent is not a directory: {path}")
    return path


def plan_native_install(
    checkout: Path, skills: Mapping[str, Path], agents: Sequence[NativeAgent],
    inherited_skills: Mapping[str, Path] | None = None,
) -> NativeInstall:
    """Plan a discovered checkout using validated skill IDs and agent definitions."""
    links = {}
    files = {}
    codex_skills = checkout / ".agents/skills"
    if skills:
        for directory in (".agents/skills", ".claude/skills"):
            root = installation_directory(checkout, directory)
            for name, source in skills.items():
                links[root / name] = Path(os.path.relpath(source, start=root))
    if agents:
        codex_agents = installation_directory(checkout, ".codex/agents")
        claude_agents = installation_directory(checkout, ".claude/agents")
        for agent in agents:
            files[codex_agents / f"{agent.agent_id}.toml"] = render_codex(
                agent, skill_root=codex_skills, inherited_skills=inherited_skills
            )
            files[claude_agents / f"{agent.agent_id}.md"] = render_claude(agent)
    return NativeInstall(links, files)


BEGIN_EXCLUDE = b"# BEGIN ai-skills sync"
END_EXCLUDE = b"# END ai-skills sync"
OUTPUT_NAME = re.compile(
    r"(?:\.agents/skills|\.claude/(?:skills|agents)|\.codex/agents)/[A-Za-z0-9][A-Za-z0-9._@-]*"
)
HASH = re.compile(r"[0-9a-f]{64}")
Content = bytes | str


@dataclass(frozen=True)
class Entry:
    content: Content
    mode: int
    device: int
    inode: int
    modified: int


@dataclass(frozen=True)
class Change:
    path: Path
    before: Entry | None
    content: Content | None


def read_entry(path: Path) -> Entry | None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(info.st_mode):
        content = os.readlink(path)
    elif stat.S_ISREG(info.st_mode):
        content = path.read_bytes()
    else:
        raise ValueError(f"conflicting filesystem entry: {path}")
    return Entry(content, stat.S_IMODE(info.st_mode), info.st_dev, info.st_ino, info.st_mtime_ns)


def fingerprint(content: Content) -> dict[str, str]:
    if isinstance(content, str):
        return {"target": content}
    return {"sha256": sha256(content).hexdigest()}


def load_receipt(path: Path, entry: Entry | None) -> tuple[dict, dict]:
    if entry is None:
        return {}, {}
    try:
        if not isinstance(entry.content, bytes):
            raise ValueError
        data = json.loads(entry.content)
        if not isinstance(data, dict) or data.keys() != {"outputs", "excludes"}:
            raise ValueError
        outputs, excludes = data["outputs"], data["excludes"]
        for records in (outputs, excludes):
            if not isinstance(records, dict):
                raise ValueError
            for name in records:
                relative = Path(name)
                if relative.is_absolute() or ".." in relative.parts or relative.as_posix() != name:
                    raise ValueError
        for record in outputs.values():
            if not isinstance(record, dict) or len(record) != 1:
                raise ValueError
            if isinstance(target := record.get("target"), str):
                if not target or Path(target).is_absolute():
                    raise ValueError
            elif not isinstance(digest := record.get("sha256"), str) or not HASH.fullmatch(digest):
                raise ValueError
        if not all(isinstance(digest, str) and HASH.fullmatch(digest) for digest in excludes.values()):
            raise ValueError
    except (ValueError, RecursionError):
        raise ValueError(f"invalid sync receipt: {path}") from None
    return outputs, excludes


def plan_change(
    changes: list[Change], path: Path, before: Entry | None, content: Content | None
) -> None:
    if (before.content if before else None) != content:
        changes.append(Change(path, before, content))


def read_owned_output(path: Path, previous: dict | None) -> Entry | None:
    before = read_entry(path)
    if before is not None and previous != fingerprint(before.content):
        raise ValueError(f"unmanaged or modified installation: {path}")
    return before


def recorded_outputs(root: Path, checkout: Path, outputs: dict) -> set[str]:
    prefix = checkout.relative_to(root).as_posix() + "/"
    return {name for name in outputs
            if name.startswith(prefix) and OUTPUT_NAME.fullmatch(name.removeprefix(prefix))}


def compare_outputs(
    root: Path, checkout: Path, native: NativeInstall, previous: dict, changes: list[Change]
) -> None:
    desired: dict[Path, Content] = {path: os.fspath(target) for path, target in native.links.items()}
    desired.update((path, text.encode("utf-8")) for path, text in native.files.items())
    stale = {root / name for name in recorded_outputs(root, checkout, previous)} - desired.keys()
    paths = desired.keys() | stale
    check_tracked(checkout, paths)
    for path in sorted(paths):
        installation_directory(root, os.fspath(path.parent.relative_to(root)))
        name = path.relative_to(root).as_posix()
        before = read_owned_output(path, previous.get(name))
        content = desired.get(path)
        plan_change(changes, path, before, content)
        if content is None:
            previous.pop(name, None)
        else:
            previous[name] = fingerprint(content)


def check_tracked(checkout: Path, paths: set[Path]) -> None:
    if not paths:
        return
    ignore_case = git(checkout, "config", "--type=bool", "--get", "core.ignorecase", check=False)
    relative = {path.relative_to(checkout) for path in paths}
    if ignore_case == "true":
        relative = {Path(path.as_posix().casefold()) for path in relative}
    if len(relative) != len(paths):
        raise ValueError(f"conflicting installation paths in {checkout}")
    parents = {parent for path in relative for parent in path.parents}
    for name in filter(None, git(checkout, "ls-files", "-z", "--cached").split("\0")):
        tracked = Path(name.casefold() if ignore_case == "true" else name)
        if tracked in relative or tracked in parents or not relative.isdisjoint(tracked.parents):
            raise ValueError(f"tracked destination conflicts with installation: {checkout / name}")


def check_exclusions(checkout: Path, exclude: Path, paths: set[str]) -> None:
    if not paths:
        return
    result = subprocess.run(
        ["git", "-C", str(checkout), "check-ignore", "--no-index", "-v", "-z", "--stdin"],
        input=b"".join(os.fsencode(path) + b"\0" for path in sorted(paths)),
        capture_output=True,
    )
    if result.returncode not in (0, 1):
        raise ValueError(f"cannot check Git exclusions in {checkout}")
    fields = result.stdout.split(b"\0")[:-1]
    for index in range(0, len(fields), 4):
        source, _, pattern, name = fields[index:index + 4]
        if pattern.startswith(b"!"):
            rule_file = checkout / os.fsdecode(source)
            if rule_file == exclude or (
                rule_file.name == ".gitignore" and rule_file.is_relative_to(checkout)
            ):
                raise ValueError(f"ineffective Git exclusion: {checkout / os.fsdecode(name)}")


def check_shared_exclusions(
    exclude: Path, checkouts: Mapping[Path, NativeInstall], rules: set[str]
) -> None:
    if not rules:
        return
    for checkout in registered_checkouts(next(iter(checkouts))):
        if checkout in checkouts or not real_directory(checkout):
            continue
        if git(checkout, "rev-parse", "--show-toplevel", check=False) != str(checkout):
            continue
        if (
            git_path(checkout, "--git-path", "info/exclude") != exclude
            or not has_worktree_backlink(checkout)
        ):
            continue
        ignore_case = git(checkout, "config", "--type=bool", "--get", "core.ignorecase", check=False)
        magic = ":(literal,icase)" if ignore_case == "true" else ":(literal)"
        pathspecs = [magic + path for path in sorted(rules)]
        matches = git(checkout, "ls-files", "--others", "--exclude-standard", "-z", "--", *pathspecs)
        if matches:
            collision = matches.split("\0", 1)[0]
            raise ValueError(f"shared Git exclusion would hide an unmanaged path: {checkout / collision}")


def compare_exclude(
    path: Path, paths: set[str], previous: str | None, changes: list[Change]
) -> tuple[str | None, set[str]]:
    before = read_entry(path)
    if before and not isinstance(before.content, bytes):
        raise ValueError(f"Git exclude file is a symlink: {path}")
    original = before.content if before else b""
    lines = original.splitlines(keepends=True)
    markers = [
        index for index, line in enumerate(lines)
        if line.rstrip(b"\r\n") in (BEGIN_EXCLUDE, END_EXCLUDE)
    ]
    newline = b"\r\n" if lines and lines[0].endswith(b"\r\n") else b"\n"
    previous_paths = set()
    if markers:
        if len(markers) != 2:
            raise ValueError(f"conflicting sync block in Git exclude file: {path}")
        start, end = markers
        block = b"".join(lines[start:end + 1])
        if sha256(block).hexdigest() != previous:
            raise ValueError(f"unmanaged or modified sync block in Git exclude file: {path}")
        newline = b"\r\n" if lines[start].endswith(b"\r\n") else b"\n"
        previous_paths = {
            os.fsdecode(line.rstrip(b"\r\n").removeprefix(b"/"))
            for line in lines[start + 1:end]
        }
        del lines[start:end + 1]
    else:
        start = 0

    content = b"".join(lines)
    digest = None
    if paths:
        rules = [b"/" + os.fsencode(name) for name in sorted(paths)]
        block = newline.join([BEGIN_EXCLUDE, *rules, END_EXCLUDE, b""])
        lines.insert(start, block)
        content = b"".join(lines)
        digest = sha256(block).hexdigest()
    plan_change(changes, path, before, content if before or paths else None)
    return digest, paths - previous_paths


def plan_receipt(path: Path, before: Entry | None, outputs: dict, excludes: dict,
                 changes: list[Change]) -> None:
    if before or outputs or excludes:
        data = {"outputs": outputs, "excludes": excludes}
        content = (json.dumps(data, sort_keys=True, indent=2) + "\n").encode("utf-8")
        plan_change(changes, path, before, content)


def plan_checkout_removal(
    root: Path, checkout: Path, *, removed: bool = False,
) -> tuple[list[Change], list[Change]]:
    receipt = installation_directory(root, ".sync") / "receipt.json"
    before = read_entry(receipt)
    outputs, excludes = load_receipt(receipt, before)
    generated = []
    if removed:
        for name in recorded_outputs(root, checkout, outputs):
            del outputs[name]
    else:
        compare_outputs(root, checkout, NativeInstall({}, {}), outputs, generated)
    changes = []
    plan_receipt(receipt, before, outputs, excludes, changes)
    return generated, changes


def compare_install(
    root: Path, repositories: Mapping[Path, Mapping[Path, NativeInstall]],
    workspaces: Mapping[Path, NativeInstall] | None = None,
) -> list[Change]:
    receipt = installation_directory(root, ".sync") / "receipt.json"
    before = read_entry(receipt)
    outputs, excludes = load_receipt(receipt, before)
    changes = []
    for directory, native in (workspaces or {}).items():
        compare_outputs(root, directory, native, outputs, changes)
    for exclude, checkouts in sorted(repositories.items()):
        name = exclude.relative_to(root).as_posix()
        installation_directory(root, os.fspath(exclude.parent.relative_to(root)))
        rules = set()
        for checkout, native in sorted(checkouts.items()):
            compare_outputs(root, checkout, native, outputs, changes)
            paths = {path.relative_to(checkout).as_posix() for path in native.links.keys() | native.files.keys()}
            check_exclusions(checkout, exclude, paths)
            rules.update(paths)
        digest, added_rules = compare_exclude(exclude, rules, excludes.get(name), changes)
        check_shared_exclusions(exclude, checkouts, added_rules)
        if digest is None:
            excludes.pop(name, None)
        else:
            excludes[name] = digest
    plan_receipt(receipt, before, outputs, excludes, changes)
    return changes


def rename_without_overwrite(source: Path, destination: Path, *, exchange: bool = False) -> None:
    # POSIX rename can discard the destination. Exchange keeps it available for verification.
    libc = ctypes.CDLL(None, use_errno=True)
    src, dst = os.fsencode(source), os.fsencode(destination)
    if sys.platform == "darwin":
        flags = 2 if exchange else 4  # RENAME_SWAP or RENAME_EXCL
        result = libc.renamex_np(src, dst, flags)
    elif sys.platform == "linux" and hasattr(libc, "renameat2"):
        flags = 2 if exchange else 1  # RENAME_EXCHANGE or RENAME_NOREPLACE
        at_fdcwd = -100
        result = libc.renameat2(at_fdcwd, src, at_fdcwd, dst, flags)
    else:
        raise OSError(errno.ENOTSUP, "safe rename is unavailable", str(destination))
    if result != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(source), None, str(destination))


class RecoveryRequired(ValueError):
    pass


def restore_displaced(path: Path, displaced: Path, written: Entry | None) -> None:
    try:
        if written is not None:
            candidate = displaced.with_name("published")
            try:
                rename_without_overwrite(path, candidate)
            except FileNotFoundError:
                pass
            else:
                if read_entry(candidate) != written:
                    rename_without_overwrite(candidate, path)
                    raise ValueError(f"destination changed again during recovery: {path}")
        rename_without_overwrite(displaced, path)
    except (OSError, ValueError, KeyboardInterrupt) as error:
        raise RecoveryRequired(
            f"{path} changed during sync; recovery entries retained in {displaced.parent}"
        ) from error


def verify_displaced(path: Path, displaced: Path, before: Entry, written: Entry | None) -> None:
    try:
        if read_entry(displaced) != before:
            raise ValueError(f"destination changed during sync: {path}")
    except (OSError, ValueError, KeyboardInterrupt):
        restore_displaced(path, displaced, written)
        raise


def replace_entry(
    path: Path,
    before: Entry | None,
    content: Content | None,
    *,
    mode: int | None = None,
    record: Callable[[Entry | None], None] | None = None,
) -> None:
    directory = Path(tempfile.mkdtemp(prefix=".ai-skills-", dir=path.parent))
    staged = directory / "entry"
    keep_stage = False
    try:
        written = None
        if isinstance(content, str):
            staged.symlink_to(content)
        elif content is not None:
            staged.write_bytes(content)
            staged.chmod(mode if mode is not None else (before.mode if before else 0o644))
        if content is not None:
            written = read_entry(staged)
        if read_entry(path) != before:
            raise ValueError(f"destination changed during sync: {path}")
        if before is None:
            os.link(staged, path, follow_symlinks=False)
        else:
            if content is None:
                rename_without_overwrite(path, staged)
            else:
                rename_without_overwrite(staged, path, exchange=True)
            verify_displaced(path, staged, before, written)
        if record is not None:
            record(written)
    except RecoveryRequired:
        keep_stage = True
        raise
    finally:
        if not keep_stage:
            shutil.rmtree(directory)


def create_parents(root: Path, parent: Path, created: dict[Path, os.stat_result]) -> None:
    path = root
    for part in parent.relative_to(root).parts:
        path /= part
        try:
            path.mkdir()
        except FileExistsError:
            if path.is_symlink() or not path.is_dir():
                raise ValueError(f"installation parent changed during sync: {path}") from None
        else:
            created[path] = path.lstat()


def remove_created_directory(path: Path, created: os.stat_result) -> None:
    if not os.path.samestat(path.lstat(), created):
        return
    stage = Path(tempfile.mkdtemp(prefix=".ai-skills-", dir=path.parent))
    captured = stage / "directory"
    keep_stage = False
    try:
        try:
            rename_without_overwrite(path, captured)
            if os.path.samestat(captured.lstat(), created):
                captured.rmdir()
                return
        except (OSError, KeyboardInterrupt) as error:
            if not os.path.lexists(captured):
                raise
            if isinstance(error, KeyboardInterrupt):
                restore_displaced(path, captured, None)
                raise
        restore_displaced(path, captured, None)
    except RecoveryRequired:
        keep_stage = True
        raise
    finally:
        if not keep_stage:
            stage.rmdir()


def apply_install(root: Path, changes: Sequence[Change]) -> None:
    interrupted = False

    def defer_interrupt(_signum, _frame):
        nonlocal interrupted
        interrupted = True

    if not changes:
        return
    if threading.current_thread() is not threading.main_thread():
        _apply_changes(root, changes, lambda: interrupted)
        return
    # A syscall may move an entry before Python observes SIGINT. Finish recording
    # or recovering that move before interrupting the transaction.
    previous = signal.signal(signal.SIGINT, defer_interrupt)
    try:
        _apply_changes(root, changes, lambda: interrupted)
    finally:
        signal.signal(signal.SIGINT, previous)


def _apply_changes(root: Path, changes: Sequence[Change], interrupted: Callable[[], bool]) -> None:
    applied = []
    created = {}
    try:
        for change in changes:
            if interrupted():
                raise KeyboardInterrupt
            create_parents(root, change.path.parent, created)
            replace_entry(
                change.path, change.before, change.content,
                record=lambda written: applied.append((change, written)),
            )
        if interrupted():
            raise KeyboardInterrupt
    except (OSError, ValueError, KeyboardInterrupt) as error:
        skipped = []
        for change, written in reversed(applied):
            try:
                installation_directory(root, os.fspath(change.path.parent.relative_to(root)))
                if read_entry(change.path) != written:
                    skipped.append(str(change.path))
                elif change.before is None:
                    replace_entry(change.path, written, None)
                else:
                    replace_entry(change.path, written, change.before.content, mode=change.before.mode)
            except RecoveryRequired as recovery:
                skipped.append(str(recovery))
            except (OSError, ValueError, KeyboardInterrupt):
                skipped.append(str(change.path))
        for directory, created_info in reversed(created.items()):
            try:
                installation_directory(root, os.fspath(directory.parent.relative_to(root)))
                remove_created_directory(directory, created_info)
            except RecoveryRequired as recovery:
                skipped.append(str(recovery))
            except KeyboardInterrupt:
                skipped.append(str(directory))
            except (OSError, ValueError):
                continue
        cancelled = isinstance(error, KeyboardInterrupt)
        interrupted_during_failure = interrupted() and not cancelled
        if skipped or interrupted_during_failure:
            message = "Sync interrupted" if cancelled else str(error)
            if interrupted_during_failure:
                message += "; sync interrupted"
            if skipped:
                message += "; rollback left changed or inaccessible paths: " + ", ".join(skipped)
            raise ValueError(message) from error
        raise
