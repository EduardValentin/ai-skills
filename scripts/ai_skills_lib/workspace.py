"""Load and validate workspace selections without inspecting installed tools."""

from __future__ import annotations

import argparse
import fcntl
import os
import re
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import yaml

from scripts.sync_native_agents import ManifestLoader, NativeAgent, load_agents, repo_root

from .checkouts import ProjectCheckouts, discover_checkouts, has_head_commit
from .codex_hook import workspace_hook
from .install import NativeInstall, apply_install, compare_install, installation_directory, plan_native_install


SELECTIONS = ("skills", "agents", "workflows", "required_plugins")
PROJECT_FIELDS = {*SELECTIONS, "mcps"}
MCP_FIELDS = {"command", "args", "env", "url", "headers", "oauth", "enabled"}
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._@-]*")
PROJECT_NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._ -]*[A-Za-z0-9_-])?")
URL_START = re.compile(r"[\x00-\x20]*(?:[a-z][a-z0-9+.-]*:)?//", re.IGNORECASE)
ENV_REFERENCE = re.compile(r"(?:Bearer |Basic )?\$\{[A-Za-z_][A-Za-z0-9_]*\}")


def load_workspace(path: Path) -> dict:
    try:
        config = yaml.load(path.read_text(encoding="utf-8"), Loader=ManifestLoader)
    except (ValueError, TypeError, yaml.YAMLError):
        raise ValueError(f"{path}: invalid or duplicate-key workspace YAML") from None
    if not isinstance(config, dict):
        raise ValueError(f"{path}: workspace must be a mapping")
    return config


def mapping(value, context: str, fields: set[str] | None = None) -> dict:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise ValueError(f"{context} must be a mapping with string keys")
    if fields is not None and value.keys() - fields:
        raise ValueError(f"{context} contains unknown keys")
    return value


def validate_project_name(project: str) -> None:
    if not isinstance(project, str) or not PROJECT_NAME.fullmatch(project):
        raise ValueError("project name must be a safe path segment")


def selections(config: dict, field: str) -> list[str]:
    values = config.get(field, [])
    if not isinstance(values, list) or not all(
        isinstance(value, str) and IDENTIFIER.fullmatch(value) for value in values
    ):
        raise ValueError(f"{field} must be a list of safe string IDs")
    return values


def credential_field(name: str) -> bool:
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    name = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return bool(re.search(
        r"(?:^|_)(?:token|secret|password|pgpassword|passwd|auth|authorization|cookie"
        r"|api_?key|private_?key|credential)s?(?:_|$)",
        name,
    ))


def credential_reference(value) -> bool:
    if isinstance(value, str):
        return bool(ENV_REFERENCE.fullmatch(value))
    if not isinstance(value, dict):
        return False
    if value.keys() == {"stored"}:
        return value["stored"] is True
    return (
        {"secretRef"} <= value.keys() <= {"secretRef", "prefix"}
        and isinstance(value["secretRef"], str)
        and bool(value["secretRef"].strip())
        and isinstance(value.get("prefix", ""), str)
    )


def require_reference(value) -> None:
    if not credential_reference(value):
        raise ValueError("MCP credentials must use environment or stored credential references")


def validate_mcp_url(value: str, *, endpoint: bool = False) -> None:
    try:
        url = urlsplit(value)
        port = url.port if endpoint else None
    except ValueError:
        raise ValueError("MCP url is invalid") from None
    if url.username is not None or any(
        credential_field(key) for key, _ in parse_qsl(url.query, keep_blank_values=True)
    ):
        raise ValueError("MCP credentials must be supplied through references outside the URL")
    if endpoint and (
        url.scheme not in {"http", "https"} or not url.hostname or port == 0
        or re.search(r"[\s\x00-\x1f\x7f\\]", value)
        or not re.fullmatch(r"(?:\[[^\]]+\]|[^:\[\]]+)(?::[0-9]+)?", url.netloc)
    ):
        raise ValueError("MCP url must be an absolute HTTP or HTTPS endpoint with a valid host and port")


def validate_mcp_url_argument(value: str) -> bool:
    candidate = re.sub(r"[\t\r\n]", "", value).strip()
    if not URL_START.match(candidate):
        return False
    validate_mcp_url(candidate)
    return True


def validate_mcp_fields(server: dict) -> None:
    for field in ("command", "url"):
        if field in server and (not isinstance(server[field], str) or not server[field].strip()):
            raise ValueError(f"MCP {field} must be a non-empty string")
    if "url" in server:
        validate_mcp_url(server["url"], endpoint=True)

    if "enabled" in server and type(server["enabled"]) is not bool:
        raise ValueError("MCP enabled must be a boolean")
    args = server.get("args", [])
    if not isinstance(args, list) or not all(isinstance(arg, str) for arg in args):
        raise ValueError("MCP args must be a list of strings")
    for index, arg in enumerate(args):
        if validate_mcp_url_argument(arg):
            continue
        option, equals, value = arg.partition("=")
        if equals:
            validate_mcp_url_argument(value)
        if (equals or option.startswith("-")) and credential_field(option):
            next_value = args[index + 1] if index + 1 < len(args) else None
            require_reference(value if equals else next_value)
        header, colon, value = arg.partition(":")
        if colon and credential_field(header):
            require_reference(value.strip())

    for field in ("env", "headers"):
        for key, value in mapping(server.get(field, {}), f"MCP {field}").items():
            if isinstance(value, str):
                validate_mcp_url_argument(value)
            if credential_field(key) or not isinstance(value, str):
                require_reference(value)
    if "oauth" in server:
        oauth = mapping(server["oauth"], "MCP oauth", {"clientId", "clientSecret"})
        if not isinstance(oauth.get("clientId"), str) or not oauth["clientId"].strip():
            raise ValueError("MCP oauth clientId must be a non-empty string")
        if "clientSecret" in oauth:
            require_reference(oauth["clientSecret"])


def mcp_declarations(config: dict) -> dict:
    servers = mapping(config.get("mcps", {}), "mcps")
    for name, server in servers.items():
        if not IDENTIFIER.fullmatch(name):
            raise ValueError("MCP server name must be a safe string ID")
        validate_mcp_fields(mapping(server, "MCP definition", MCP_FIELDS))
    return servers


def merge_mcps(defaults: dict, additions: dict) -> dict:
    merged = {}
    for name in sorted(defaults.keys() | additions.keys()):
        base = defaults.get(name, {})
        extra = additions.get(name, {})
        if any(base[key] != extra[key] for key in base.keys() & extra.keys()):
            raise ValueError(f"conflicting MCP definition for {name}")
        server = base | extra
        if "command" in server:
            valid = not server.keys() & {"url", "headers", "oauth"}
        elif "url" in server:
            valid = not server.keys() & {"args", "env"}
        else:
            valid = server.keys() == {"enabled"}
        if not valid:
            raise ValueError(f"invalid MCP transport fields for {name}")
        merged[name] = deepcopy(server)
    return merged


def resolve(config: dict, project: str | None) -> dict:
    mapping(config, "workspace", PROJECT_FIELDS | {"projects", "discovery"})
    projects = mapping(config.get("projects", {}), "projects")
    if project is not None:
        validate_project_name(project)
    for project_name in projects:
        validate_project_name(project_name)

    extra = config.get("projects", {}).get(project, {})
    result = {}
    mapping(extra, "project selection", PROJECT_FIELDS)
    for field in SELECTIONS:
        result[field] = sorted(set(selections(config, field)) | set(selections(extra, field)))
    result["mcps"] = merge_mcps(mcp_declarations(config), mcp_declarations(extra))
    return result


def validate_workspace(
    config: dict, *, skill_ids: set[str], agents: dict[str, NativeAgent], workflow_names: set[str]
) -> None:
    if config.get("discovery", "checkout") not in ("checkout", "workspace"):
        raise ValueError("discovery must be checkout or workspace")
    defaults = resolve(config, None)
    catalog = (
        ("skills", "skill", skill_ids),
        ("agents", "agent", agents.keys()),
        ("workflows", "workflow", workflow_names),
    )
    for project in [None, *sorted(config.get("projects", {}))]:
        try:
            effective = defaults if project is None else resolve(config, project)
            for field, kind, known in catalog:
                missing = sorted(set(effective[field]) - known)
                if missing:
                    raise ValueError(f"unknown {kind} IDs: {', '.join(missing)}")
            for agent_id in effective["agents"]:
                agent = agents[agent_id]
                validate_preloads(agent, effective["skills"])
        except ValueError as error:
            if project is None:
                raise
            raise ValueError(f"project {project}: {error}") from None


def provider_preloads(agent: NativeAgent, harness: str) -> set[str]:
    additional = (agent.codex.get("preload_skills", []) if harness == "codex"
                  else agent.claude.get("skills", []))
    return set(agent.preload_skills) | set(additional)


def validate_preloads(agent: NativeAgent, skills: list[str]) -> None:
    preloads = provider_preloads(agent, "codex") | provider_preloads(agent, "claude")
    missing = sorted(preloads - set(skills))
    if missing:
        raise ValueError(f"{agent.agent_id} requires preload skills: {', '.join(missing)}")


def skill_catalog(root: Path) -> dict[str, Path]:
    skills = {}
    for skill in sorted(root.glob("skills/*/*/SKILL.md")):
        skill_id = skill.parent.name
        if skill_id in skills:
            raise ValueError(f"duplicate canonical skill ID: {skill_id}")
        skills[skill_id] = skill.parent
    return skills


def validated_workspace(path: Path, agents: list[NativeAgent], skills: dict[str, Path]) -> dict:
    root = path.parents[2]
    workflow_names = {path.stem for path in root.glob("workflows/*.ts") if path.is_file()}
    config = load_workspace(path)
    try:
        validate_project_name(path.parent.name)
        validate_workspace(config, skill_ids=skills.keys(),
                           agents={agent.agent_id: agent for agent in agents},
                           workflow_names=workflow_names)
    except ValueError as error:
        raise ValueError(f"{path}: {error}") from None
    local = installation_directory(path.parent, "skills")
    for entry in sorted(local.glob("*/SKILL.md")):
        name = entry.parent.name
        if entry.is_symlink() or entry.parent.is_symlink() or not entry.is_file() or not IDENTIFIER.fullmatch(name):
            raise ValueError(f"invalid workspace skill: {entry}")
        if name in skills:
            raise ValueError(f"duplicate canonical skill ID: {name}")
        skills[name] = entry.parent
        config.setdefault("skills", []).append(name)
    return config


def validated_workspaces(root: Path, agents: list[NativeAgent], skills: dict[str, Path]):
    for path in sorted(root.glob("workspaces/*/workspace.yml")):
        catalog = skills.copy()
        yield path.parent, validated_workspace(path, agents, catalog), catalog


def check_workspaces(root: Path, agents: list[NativeAgent]) -> None:
    for _ in validated_workspaces(root, agents, skill_catalog(root)):
        pass


def workspace_defaults(config: dict) -> dict:
    if config.get("discovery") == "workspace":
        return resolve(config, None)
    return {"skills": [], "agents": []}


def plan_project(
    config: dict, project: str, discovered: ProjectCheckouts,
    skills: dict[str, Path], agents: dict[str, NativeAgent],
) -> dict[Path, NativeInstall]:
    selected = resolve(config, project)
    shared = workspace_defaults(config)
    selected_skills = {key: skills[key] for key in selected["skills"] if key not in shared["skills"]}
    selected_agents = [agents[key] for key in selected["agents"] if key not in shared["agents"]]
    workspace = discovered.clone.parent.parent
    inherited = {key: workspace / ".agents/skills" / key for key in shared["skills"]}
    return {
        checkout: plan_native_install(checkout, selected_skills, selected_agents, inherited)
        for checkout in (discovered.clone, *discovered.worktrees)
    }


def plan_repositories(
    root: Path, t3_projects: dict[Path, dict] | None = None, *, only: Path | None = None,
) -> tuple[dict, dict[Path, NativeInstall]]:
    skills = skill_catalog(root)
    agents = load_agents()
    agents_by_id = {agent.agent_id: agent for agent in agents}
    repositories = {}
    workspaces = {}
    for directory, config, catalog in validated_workspaces(root, agents, skills):
        if only is not None and directory != only:
            continue
        installation_directory(root, str(directory.relative_to(root)))
        shared = workspace_defaults(config)
        workspaces[directory] = plan_native_install(
            directory, {key: catalog[key] for key in shared["skills"]},
            [agents_by_id[key] for key in shared["agents"]],
        )
        if only is not None and config.get("discovery") == "workspace":
            continue
        for project, discovered in discover_checkouts(directory).items():
            checkouts = repositories.setdefault(discovered.exclude, {})
            checkouts.update(plan_project(config, project, discovered, catalog, agents_by_id))
            if t3_projects is not None and has_head_commit(discovered.clone):
                t3_projects[discovered.clone] = resolve(config, project)
    return repositories, workspaces


def sync_t3(root: Path, projects: dict[Path, dict], *, check: bool) -> int:
    from .t3 import T3Error, sync_environment, with_client

    try:
        status = with_client(root, lambda environment, call:
                             sync_environment(root, projects, environment, call, check=check))
    except T3Error as error:
        print(f"T3 sync: {error}", file=sys.stderr)
        status = 2
    except (Exception, KeyboardInterrupt):
        print("T3 sync: project or MCP operation failed", file=sys.stderr)
        status = 2
    if status == 2:
        print("T3 sync: failed", file=sys.stderr)
    else:
        print("T3 sync: changes needed" if status else "T3 sync: OK")
    return status


def sync_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="scripts/sync", description="Sync native workspace installations.")
    parser.add_argument("mode", nargs="?", choices=["t3"],
                        help="Also sync T3 projects, MCPs and workflows using AI_SKILLS_T3_CONNECTION.")
    parser.add_argument("--check", action="store_true", help="Report changes without writing them.")
    args = parser.parse_args(argv)
    t3_projects = {} if args.mode == "t3" else None
    try:
        root = repo_root()
        lock = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(lock, fcntl.LOCK_SH if args.check else fcntl.LOCK_EX)
            changes = compare_install(root, *plan_repositories(root, t3_projects))
            hook = workspace_hook(root)
            if hook:
                changes.append(hook)
            if args.check:
                for change in changes:
                    print(f"Sync needed: {change.path if change is hook else change.path.relative_to(root)}")
            else:
                base = Path(os.path.commonpath([root, hook.path.parent])) if hook else root
                apply_install(base, changes)
                if hook:
                    print("Workspace hook registered. Review and trust it with /hooks in Codex.")
            local_status = int(args.check and bool(changes))
            if t3_projects is not None:
                print("Local sync: changes needed" if local_status else "Local sync: OK", flush=True)
                return max(local_status, sync_t3(root, t3_projects, check=args.check))
        finally:
            os.close(lock)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(error, file=sys.stderr)
    except KeyboardInterrupt:
        print("Sync interrupted", file=sys.stderr)
    else:
        return local_status
    if t3_projects is not None:
        print("Local sync: failed", file=sys.stderr)
        print("T3 sync: skipped", file=sys.stderr)
    return 2


def main() -> int:
    try:
        check_workspaces(repo_root(), load_agents())
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
