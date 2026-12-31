"""Generate provider launchers without sharing transcripts or user skill directories."""

import os
import re
import shlex
import shutil
import tomllib
from pathlib import Path

from .install import installation_directory


def project_map(root, rows):
    projects = {}
    for key, path in rows:
        clone = Path(path).resolve()
        workspace = clone.parent.parent
        managed = (workspace.parent == root / "workspaces" and clone.parent.name == "projects"
                   and (workspace / "workspace.yml").is_file() and (clone / ".git").exists())
        projects[key] = workspace.name if managed else None
    return projects


def busy_projects(db):
    rows = db.execute("""
        SELECT project_id FROM orchestration_v2_projection_threads
        JOIN orchestration_v2_projection_runs USING (thread_id)
        WHERE completed_at IS NULL
        UNION
        SELECT json_extract(input_json, '$.project') FROM workflow_runs WHERE ended_at IS NULL
        UNION
        SELECT t.project_id FROM workflow_runs w
        JOIN workflow_steps s ON s.run_id = w.run_id
        JOIN orchestration_v2_projection_threads t ON t.thread_id = s.thread_id
        WHERE w.ended_at IS NULL
    """)
    return {project for project, in rows if project}


def launcher(binary, home, codex, claude):
    env = {"HOME": home, "CODEX_HOME": codex, "CLAUDE_CONFIG_DIR": claude,
           "PYENV_ROOT": Path.home() / ".pyenv", "GIT_CONFIG_GLOBAL": Path.home() / ".gitconfig",
           "GH_CONFIG_DIR": Path.home() / ".config/gh", "XDG_CONFIG_HOME": home / ".config",
           "XDG_DATA_HOME": home / ".local/share"}
    lines = ["#!/bin/sh", *[f"export {key}={shlex.quote(str(value))}" for key, value in env.items()],
             f'exec {shlex.quote(str(binary))} "$@"']
    return "\n".join(lines) + "\n"


def seed_codex(source, profile, workspace):
    config = source / "config.toml"
    if config.exists() and not (profile / "config.toml").exists():
        sections = re.split(r"(?m)(?=^\[)", config.read_text())
        text = "".join(section for section in sections
                       if not section.startswith(("[projects.", "[hooks.", "[agents.", "[desktop"))
                       or section.startswith(f'[projects."{workspace}/'))
        tomllib.loads(text)
        (profile / "config.toml").write_text(text)
    if (source / "hooks.json").is_file() and not (profile / "hooks.json").exists():
        shutil.copyfile(source / "hooks.json", profile / "hooks.json")
    if (source / "auth.json").is_file() and not os.path.lexists(profile / "auth.json"):
        (profile / "auth.json").symlink_to(source / "auth.json")


def provision(workspace, name, source, check):
    codex = workspace / ".codex"
    claude = workspace / (".claude-api" if name == "claude-api" else ".claude")
    profile = codex if name == "codex" else claude
    home = workspace / ".providers" / name
    binary = "codex" if name == "codex" else "claude"
    executable = Path.home() / ".local/bin" / binary
    if not executable.is_file():
        raise ValueError(f"missing provider executable: {executable}")
    for path in (codex, claude, home, workspace / ".agents/skills"):
        installation_directory(workspace, str(path.relative_to(workspace)))
        if not check:
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not path.is_dir():
            raise ValueError(f"missing provider directory: {path}")
    for directory, target in {".agents": workspace / ".agents", ".codex": codex, ".claude": claude}.items():
        link = home / directory
        if not check and not os.path.lexists(link):
            link.symlink_to(target, target_is_directory=True)
        if not link.is_symlink() or link.resolve() != target:
            raise ValueError(f"unexpected provider directory: {link}")
    if not check:
        if name == "codex":
            seed_codex(source, profile, workspace)
        elif (source / "settings.json").is_file() and not (profile / "settings.json").exists():
            shutil.copyfile(source / "settings.json", profile / "settings.json")
    command = home / "launch"
    content = launcher(executable, home, codex, claude)
    if not check and not os.path.lexists(command):
        with command.open("x") as out:
            out.write(content)
        command.chmod(0o700)
    if command.is_symlink() or command.read_text() != content or not os.access(command, os.X_OK):
        raise ValueError(f"unexpected launcher: {command}")
    return {"homePath": str(profile), "binaryPath": str(command)}


def configure(root, settings, projects, check, busy=frozenset()):
    instances = settings["providerInstances"]
    bindings = {}
    for group in sorted(set(projects.values()) - {None}):
        workspace = root / "workspaces" / group
        profiles = {"codex": "codex", "claude": "claudeAgent"}
        if group == "job":
            profiles.update({"claude": "claudeAgent_claude_job_sub", "claude-api": "claudeAgent_claude_job"})
        for name, original in profiles.items():
            parent = instances[original]
            driver = parent["driver"]
            key = f"{driver}_aw_{group}" + ("_api" if name == "claude-api" else "")
            if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,63}", key):
                raise ValueError(f"unsupported provider ID: {key}")
            config = parent.get("config", {})
            source = Path(config.get("homePath") or ("~/.codex" if name == "codex" else "~/.claude")).expanduser()
            paths = provision(workspace, name, source, check)
            label = {"codex": "Codex", "claude": "Claude Sub" if group == "job" else "Claude",
                     "claude-api": "Claude API"}[name]
            provider = instances.setdefault(key, {**parent, "displayName": f"{label} · {group.title()}",
                                                  "config": {**config, **paths}})
            if provider["driver"] != driver or any(provider["config"].get(k) != v for k, v in paths.items()):
                raise ValueError(f"conflicting provider: {key}")
            bindings[key] = group
    overrides = settings.setdefault("projectSettingsOverrides", {})
    for project, group in projects.items():
        if project in busy:
            continue
        selection = overrides.setdefault(project, {})
        flags = selection.setdefault("providerInstances", {})
        for key, provider in instances.items():
            if key in bindings or (group and provider["driver"] in {"codex", "claudeAgent"}):
                flags.setdefault(key, {})["enabled"] = bool(group and bindings.get(key) == group)
        if group:
            current = selection.get("defaultModelSelection") or {}
            if not flags.get(current.get("instanceId"), {}).get("enabled"):
                config_path = root / "workspaces" / group / ".codex/config.toml"
                model = tomllib.loads(config_path.read_text()).get("model")
                if not model:
                    raise ValueError(f"set a default Codex model in {config_path}")
                selection["defaultModelSelection"] = {"instanceId": f"codex_aw_{group}", "model": model}
