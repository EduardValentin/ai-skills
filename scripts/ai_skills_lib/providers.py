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
    if parent["driver"] == "codex":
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


# T3 formats the instance ID when its label matches the driver name.
MANAGED_CODEX = "Codex"


def alias_identity(group, original, driver):
    # Preserve the instance IDs and launchers that existing threads reference.
    if original == "codex":
        return MANAGED_CODEX, "codex"
    if original == "claudeAgent_claude_job":
        return f"claudeAgent_aw_{group}_api", "claude-api"
    if original == ("claudeAgent_claude_job_sub" if group == "job" else "claudeAgent"):
        return f"claudeAgent_aw_{group}", "claude"
    return f"{driver}_aw_{group}_{original}", original


def configure(root, settings, projects, check, busy=frozenset()):
    instances = settings["providerInstances"]
    accounts = {
        key: provider for key, provider in instances.items()
        if provider["driver"] in {"codex", "claudeAgent"}
        and key != MANAGED_CODEX
        and not key.startswith(("codex_aw_", "claudeAgent_aw_"))
    }
    previous = set(instances)
    groups = {
        group for group in set(projects.values()) - {None}
        if load_workspace(root / "workspaces" / group / "workspace.yml").get("discovery") == "workspace"
    }
    bindings = {}
    for group in sorted(groups):
        workspace = root / "workspaces" / group
        for original, parent in accounts.items():
            driver = parent["driver"]
            key, name = alias_identity(group, original, driver)
            if key == MANAGED_CODEX and key in bindings:
                continue
            if key in bindings:
                raise ValueError(f"duplicate provider ID: {key}")
            if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,63}", key):
                raise ValueError(f"unsupported provider ID: {key}")
            config = discovery_config(root, workspace, name, parent, check)
            label = parent.get("displayName") or {"codex": "Codex", "claudeAgent": "Claude"}.get(original, original)
            current = instances.get(key)
            if current:
                old = current.get("config", {})
                legacy = str(workspace / ".providers" / name / "launch")
                if current["driver"] != driver or old.get("binaryPath") not in (legacy, config.get("binaryPath")):
                    raise ValueError(f"conflicting provider: {key}")
            provider = {**parent, "displayName": label, "config": config}
            owners = groups if key == MANAGED_CODEX else {group}
            if key == MANAGED_CODEX and current and current != provider:
                raise ValueError(f"conflicting provider: {key}")
            if current != provider:
                for project in busy:
                    if projects.get(project) in owners:
                        raise ValueError(f"provider change deferred while {projects[project]} is active")
            instances[key] = provider
            bindings[key] = owners
    retired = {}
    if MANAGED_CODEX in bindings:
        for group in groups:
            key = f"codex_aw_{group}"
            if key in instances:
                if instances[key] != instances[MANAGED_CODEX]:
                    raise ValueError(f"conflicting provider: {key}")
                retired[key] = group
    overrides = settings.setdefault("projectSettingsOverrides", {})
    for key, group in retired.items():
        if any(projects.get(p) == group for p in busy):
            raise ValueError(f"provider change deferred while {group} is active")
        del instances[key]
        for selection in overrides.values():
            selection.get("providerInstances", {}).pop(key, None)
            current = selection.get("defaultModelSelection") or {}
            if current.get("instanceId") == key:
                current["instanceId"] = MANAGED_CODEX
    for project, group in projects.items():
        if project in busy or (group and group not in groups):
            # New aliases are visible by default, including in unrelated active projects.
            for key in bindings.keys() - previous:
                flags = overrides.setdefault(project, {}).setdefault("providerInstances", {})
                flags[key] = {"enabled": False}
            continue
        selection = overrides.setdefault(project, {})
        flags = selection.setdefault("providerInstances", {})
        for key, owners in bindings.items():
            flags.setdefault(key, {})["enabled"] = group in owners
        if group:
            for original in accounts:
                flags.setdefault(original, {})["enabled"] = False
            current = selection.get("defaultModelSelection") or {}
            selected = current.get("instanceId")
            if selected in accounts:
                key, _ = alias_identity(group, selected, accounts[selected]["driver"])
                selection["defaultModelSelection"] = {**current, "instanceId": key}
            elif "codex" in accounts and (not selected or (selected in bindings and group not in bindings[selected])):
                home = instances["codex"].get("config", {}).get("homePath") or "~/.codex"
                config_path = Path(home).expanduser() / "config.toml"
                model = tomllib.loads(config_path.read_text()).get("model")
                if not model:
                    raise ValueError(f"set a default Codex model in {config_path}")
                selection["defaultModelSelection"] = {"instanceId": MANAGED_CODEX, "model": model}
