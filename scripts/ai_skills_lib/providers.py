"""Scope native discovery to a managed workspace while keeping the original provider account."""

import os
import re
import shlex
import tomllib
from pathlib import Path

from .install import installation_directory
from .workspace import load_workspace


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


def discovery_config(root, workspace, name, parent, check):
    config = dict(parent.get("config", {}))
    if name == "codex":
        args = shlex.split(config.get("launchArgs", ""))
        if any("project_root_markers" in arg for arg in args):
            raise ValueError("the original Codex provider already sets project_root_markers")
        config["launchArgs"] = shlex.join([*args, "-c", 'project_root_markers=["workspace.yml"]'])
        return config

    binary = config.get("binaryPath") or "claude"
    executable = Path(binary).expanduser()
    if not executable.is_absolute():
        executable = Path.home() / ".local/bin" / binary
    if not os.access(executable, os.X_OK):
        raise ValueError(f"missing provider executable: {executable}")
    directory = installation_directory(root, f".sync/launchers/{workspace.name}")
    command = directory / name
    program = shlex.quote(str(executable))
    content = (
        "#!/bin/sh\n"
        f'case "$1" in auth|plugin|plugins|--version|--help) exec {program} "$@" ;; esac\n'
        f'exec {program} --add-dir {shlex.quote(str(workspace))} "$@"\n'
    )
    if not check and not os.path.lexists(command):
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with command.open("x") as out:
            out.write(content)
        command.chmod(0o700)
    if command.is_symlink() or command.read_text() != content or not os.access(command, os.X_OK):
        raise ValueError(f"unexpected launcher: {command}")
    config["binaryPath"] = str(command)
    return config


def configure(root, settings, projects, check, busy=frozenset()):
    instances = settings["providerInstances"]
    bindings = {}
    for group in sorted(set(projects.values()) - {None}):
        workspace = root / "workspaces" / group
        if load_workspace(workspace / "workspace.yml").get("discovery") != "workspace":
            continue
        profiles = {"codex": "codex", "claude": "claudeAgent"}
        if group == "job":
            profiles.update({"claude": "claudeAgent_claude_job_sub", "claude-api": "claudeAgent_claude_job"})
        for name, original in profiles.items():
            if original not in instances:
                raise ValueError(f"missing base provider: {original}")
            parent = instances[original]
            driver = parent["driver"]
            key = f"{driver}_aw_{group}" + ("_api" if name == "claude-api" else "")
            if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,63}", key):
                raise ValueError(f"unsupported provider ID: {key}")
            config = discovery_config(root, workspace, name, parent, check)
            label = {"codex": "Codex", "claude": "Claude Sub" if group == "job" else "Claude",
                     "claude-api": "Claude API"}[name]
            current = instances.get(key)
            if current:
                old = current.get("config", {})
                legacy = str(workspace / ".providers" / name / "launch")
                if current["driver"] != driver or old.get("binaryPath") not in (legacy, config.get("binaryPath")):
                    raise ValueError(f"conflicting provider: {key}")
            provider = {**parent, "displayName": f"{label} · {group.title()}", "config": config}
            if current != provider and any(projects.get(p) == group for p in busy):
                raise ValueError(f"provider change deferred while {group} is active")
            instances[key] = provider
            bindings[key] = group
    overrides = settings.setdefault("projectSettingsOverrides", {})
    for project, group in projects.items():
        if project in busy or (group and group not in bindings.values()):
            continue
        selection = overrides.setdefault(project, {})
        flags = selection.setdefault("providerInstances", {})
        for key, provider in instances.items():
            if key in bindings or (group and provider["driver"] in {"codex", "claudeAgent"}):
                flags.setdefault(key, {})["enabled"] = bool(group and bindings.get(key) == group)
        if group:
            current = selection.get("defaultModelSelection") or {}
            if not flags.get(current.get("instanceId"), {}).get("enabled"):
                home = instances["codex"].get("config", {}).get("homePath") or "~/.codex"
                config_path = Path(home).expanduser() / "config.toml"
                model = tomllib.loads(config_path.read_text()).get("model")
                if not model:
                    raise ValueError(f"set a default Codex model in {config_path}")
                selection["defaultModelSelection"] = {"instanceId": f"codex_aw_{group}", "model": model}
