"""Keep provider installation writes separate from user profiles."""

from __future__ import annotations

import argparse
import fcntl
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from scripts.codex_workspace import workspace_for
from scripts.sync_native_agents import repo_root
from .install import apply_install, compare_install, installation_directory, rename_without_overwrite
from .workspace import IDENTIFIER, plan_repositories, skill_catalog


def global_skills(home: Path):
    roots = {home / name for name in (".codex", ".agents", ".rovodev", ".cursor", ".gemini")}
    roots.update(home.glob(".claude*"))
    roots.update(Path(os.environ[key]).expanduser() for key in ("CODEX_HOME", "CLAUDE_CONFIG_DIR")
                 if os.environ.get(key))
    for root in sorted({p.resolve() for p in roots}):
        for path in sorted((root / "skills").glob("*/SKILL.md")):
            if path.parent.name != ".system":
                yield path.parent


def installed_skills(home: Path):
    found = {}
    for folder in (".agents", ".codex", ".claude"):
        for path in (home / folder / "skills").glob("*/SKILL.md"):
            source = path.parent.resolve()
            if not source.is_relative_to(home) or not path.is_file():
                raise ValueError(f"invalid installer output: {path}")
            if found.setdefault(path.parent.name, source) != source:
                raise ValueError(f"multiple sources for {path.parent.name}")
    if not found:
        raise ValueError("installer produced no standalone skills")
    return found


def install(root: Path, workspace: Path, args: list[str]) -> int:
    destination = installation_directory(workspace, "skills")
    with tempfile.TemporaryDirectory(dir=workspace, prefix=".install-") as temp:
        stage = Path(temp)
        home = stage / "home"
        home.mkdir()
        if args[0] == "--":
            if len(args) == 1:
                raise ValueError("expected an installer command")
            env = dict(os.environ, HOME=str(home), CODEX_HOME=str(home / ".codex"),
                       CLAUDE_CONFIG_DIR=str(home / ".claude"), XDG_CONFIG_HOME=str(home / ".config"),
                       XDG_DATA_HOME=str(home / ".local/share"))
            subprocess.run(args[1:], cwd=home, env=env, check=True)
            sources = installed_skills(home)
        else:
            sources = {}
            for arg in args:
                path = Path(arg).resolve(strict=True)
                if path.name in sources:
                    raise ValueError(f"duplicate skill: {path.name}")
                sources[path.name] = path

        shared = skill_catalog(root)
        for name, source in sources.items():
            if not IDENTIFIER.fullmatch(name) or not (source / "SKILL.md").is_file():
                raise ValueError(f"invalid skill: {source}")
            if name in shared or os.path.lexists(destination / name):
                raise ValueError(f"skill already exists: {name}")
            if stage.is_relative_to(source) or any(p.is_symlink() for p in source.rglob("*")):
                raise ValueError(f"expected a self-contained skill directory: {source}")
            shutil.copytree(source, stage / "publish" / name)

        destination.mkdir(mode=0o700, exist_ok=True)
        lock = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        published = []
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            for name in sources:
                rename_without_overwrite(stage / "publish" / name, destination / name)
                published.append(name)
            repositories = plan_repositories(root, only=workspace)
            apply_install(root, compare_install(root, *repositories))
        except BaseException:
            for name in published:
                rename_without_overwrite(destination / name, stage / "publish" / name)
            raise
        finally:
            os.close(lock)
        for name in published:
            print(f"Installed {destination / name}")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, usage="%(prog)s [--check | DIR ... | -- COMMAND ...]")
    parser.add_argument("--check", action="store_true", help="report global standalone skills")
    parser.add_argument("args", nargs=argparse.REMAINDER)
    options = parser.parse_args()
    try:
        if options.check:
            if options.args:
                parser.error("--check takes no arguments")
            paths = list(global_skills(Path.home()))
            for path in paths:
                print(f"Global skill: {path}")
            return int(bool(paths))
        if not options.args:
            parser.error("provide a skill directory or -- followed by an installer")
        root = repo_root()
        workspace = workspace_for(Path.cwd(), root)
        if workspace is None:
            raise ValueError("run inside a managed project or worktree")
        return install(root, workspace, options.args)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(error, file=sys.stderr)
        return 1
