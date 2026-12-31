"""Sync T3 projects, MCP overrides and workflows, and resolve workflow eligibility."""

from __future__ import annotations

import argparse
import fcntl
import json
import logging
import os
import re
import shlex
import stat
import subprocess
import sys
from collections.abc import Callable
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from typing import TypeVar
from urllib.parse import urlsplit

from scripts.sync_native_agents import CODEX_FAMILIES, codex_model, read_agent_body

from . import workspace
from .checkouts import T3Call, canonical_t3_path, has_head_commit, is_workspace_checkout, t3_records
from .install import (
    Change, Entry, apply_install, fingerprint, installation_directory, load_receipt,
    plan_change, plan_receipt, read_entry, read_owned_output,
)

CONNECTION_FILE = "AI_SKILLS_T3_CONNECTION"
WORKFLOW_INSTALLATION = '"__AI_SKILLS_INSTALLATION__"'
WORKFLOW_COMMAND = (
    "import os, sys; root = sys.argv.pop(1); os.environ['AI_SKILLS_REPO'] = root; "
    "sys.path.insert(0, root); from scripts.ai_skills_lib.t3 import workflow_main; "
    "raise SystemExit(workflow_main())"
)

Result = TypeVar("Result")


class T3Error(ValueError):
    """An operator-facing error containing no credentials or remote text."""


def valid_token(token: object) -> bool:
    return isinstance(token, str) and re.fullmatch(r"[A-Za-z0-9._~+/=-]+", token) is not None


def read_connection(root: Path) -> dict:
    if not os.environ.get(CONNECTION_FILE):
        raise T3Error(f"set {CONNECTION_FILE} to a private T3 connection file")
    try:
        path = Path(os.environ[CONNECTION_FILE]).expanduser().resolve(strict=True)
        if path.is_relative_to(root.resolve()):
            raise ValueError
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, encoding="utf-8") as file:
            info = os.fstat(file.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise ValueError
            config = json.load(file)
        endpoint, environment, token = (config[field] for field in ("url", "environmentId", "accessToken"))
        url = urlsplit(endpoint)
        if (url.scheme not in {"http", "https"} or url.hostname not in {"127.0.0.1", "::1"}
                or url.port is None or url.username is not None or url.path != "/mcp"
                or endpoint != f"{url.scheme}://{url.netloc}/mcp"):
            raise ValueError
        if not isinstance(environment, str) or not environment.strip():
            raise ValueError
        if not valid_token(token):
            raise ValueError
    except (OSError, KeyError, TypeError, ValueError):
        raise T3Error("invalid private T3 connection file or non-loopback MCP endpoint") from None
    return config


def connection_details(root: Path) -> tuple[str, str, str]:
    config = read_connection(root)
    return config["url"], config["environmentId"], config["accessToken"]


def with_client(root: Path, action: Callable[[str, T3Call], Result]) -> Result:
    endpoint, environment, token = connection_details(root)
    try:
        import anyio
        import httpx
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client
    except ImportError:
        raise T3Error("install the optional MCP Python SDK (mcp>=1.26,<2) for T3 access") from None

    async def connected():
        async with (
            httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}, trust_env=False,
                              follow_redirects=False, timeout=15) as http,
            streamable_http_client(endpoint, http_client=http) as (read, write, _),
            ClientSession(read, write, read_timeout_seconds=timedelta(seconds=15)) as session,
        ):
            await session.initialize()

            async def invoke(tool: str, args: dict) -> dict:
                try:
                    result = await session.call_tool(tool, args)
                    if result.isError:
                        raise ValueError
                    payload = result.structuredContent
                    if payload is None and len(result.content) == 1 and result.content[0].type == "text":
                        payload = json.loads(result.content[0].text)
                    if not isinstance(payload, dict) or "code" in payload:
                        raise ValueError
                    return payload
                except Exception:
                    raise T3Error(f"{tool} failed or was denied") from None

            if (await invoke("t3_environment_read", {})).get("environmentId") != environment:
                return None, T3Error("T3 environment identity did not match the connection file")
            def call(tool: str, args: dict) -> dict:
                return anyio.from_thread.run(invoke, tool, args)

            try:
                result = await anyio.to_thread.run_sync(action, environment, call)
            except Exception as error:
                return None, error
            return result, None

    # SDK debug logs can contain complete MCP messages, including secret fields.
    previous = logging.root.manager.disable
    logging.disable(sys.maxsize)
    try:
        value, error = anyio.run(connected)
    except Exception:
        raise T3Error("could not connect to or verify the local T3 environment") from None
    finally:
        logging.disable(previous)
    if error is not None:
        raise error
    return value


def project_index(call: T3Call) -> dict[Path, list[dict]]:
    projects: dict[Path, list[dict]] = {}
    for project in t3_records(call, "t3_project_list", "projects", "id"):
        projects.setdefault(canonical_t3_path(project["workspaceRoot"]), []).append(project)
    return projects


def matching_project(projects: dict[Path, list[dict]], clone: Path) -> dict | None:
    matches = projects.get(clone, [])
    if len(matches) > 1:
        raise T3Error("ambiguous T3 project path")
    if matches and matches[0].get("archivedAt") is not None:
        raise T3Error("archived T3 project")
    return matches[0] if matches else None


def register(call: T3Call, clone: Path) -> dict:
    try:
        call("t3_project_create", {"workspaceRoot": str(clone), "title": clone.name})
    except (OSError, T3Error):
        # The server may have committed the project before the response was lost.
        pass
    project = matching_project(project_index(call), clone)
    if project is None:
        raise T3Error("project registration failed or was denied")
    return project


def digest(value) -> str:
    return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def read_servers(call: T3Call, **scope: str) -> dict:
    servers = call("t3_mcp_servers_read", scope)["servers"]
    if not isinstance(servers, dict) or not all(isinstance(server, dict) for server in servers.values()):
        raise T3Error("invalid server list from T3")
    return servers


def server_view(server: dict) -> dict:
    defaults = {"enabled": True}
    if "command" in server:
        defaults.update(args=[], env={})
    if "url" in server:
        defaults.update(headers={})
    return defaults | server


def server_changes(inherited: dict, current: dict, desired: dict, owned: dict) -> dict:
    changes = {}
    for name in sorted(owned.keys() | desired.keys()):
        existing = current.get(name)
        wanted = desired.get(name)
        if existing is not None:
            if name not in owned:
                raise T3Error("unmanaged project MCP override conflicts with a selection")
            if digest(existing) != owned[name]:
                raise T3Error("owned MCP override changed in T3")
        if wanted is not None:
            toggle = wanted.keys() == {"enabled"}
            if toggle and name not in inherited:
                raise T3Error("MCP enabled override requires an environment server")
            if not toggle and name in inherited:
                raise T3Error("unmanaged environment MCP server conflicts with a selection")
        target = server_view(wanted) if wanted is not None else None
        if target != existing:
            changes[name] = wanted
    return changes


def sync_overrides(root: Path, call: T3Call, environment: str, inherited: dict, clone: Path,
                   project: dict | None, desired: dict, *, check: bool) -> bool:
    if project is None:
        report_manual_overrides(root, clone, {}, server_changes(inherited, {}, desired, {}))
        return False

    project_id = project["id"]
    key = digest([environment, project_id, str(clone)])
    receipt = installation_directory(root, ".sync/t3") / f"{key}.json"
    entry = read_entry(receipt)
    if entry is not None and not isinstance(entry.content, bytes):
        raise T3Error("invalid T3 MCP ownership receipt")
    owned = json.loads(entry.content) if entry is not None else {}
    if not isinstance(owned, dict) or not all(
        workspace.IDENTIFIER.fullmatch(name)
        and isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)
        for name, value in owned.items()
    ):
        raise T3Error("invalid T3 MCP ownership receipt")
    current = read_servers(call, projectId=project_id)
    changes = server_changes(inherited, current, desired, owned)
    stale = owned.keys() - (current.keys() | desired.keys())
    report_manual_overrides(root, clone, current, changes)
    if stale and not check:
        for name in stale:
            del owned[name]
        save_receipt(root, receipt, entry, owned)
    return bool(changes or (stale and check))


def report_manual_overrides(root: Path, clone: Path, current: dict, changes: dict) -> None:
    for name, server in changes.items():
        action = "remove" if server is None else "update" if name in current else "create"
        print(f"T3 MCP manual change: {clone.relative_to(root)}: {action} {name} "
              "(the T3 API lacks conditional writes)")


def save_receipt(root: Path, path: Path, entry: Entry | None, owned: dict) -> Entry | None:
    content = (json.dumps(owned, sort_keys=True) + "\n").encode() if owned else None
    apply_install(root, [Change(path, entry, content)])
    return read_entry(path)


def sync_projects(root: Path, desired: dict[Path, dict], environment: str, call: T3Call,
                  *, check: bool) -> int:
    result = 0
    projects = project_index(call)
    for clone, servers in desired.items():
        if clone.is_symlink() or not clone.is_dir() or clone.resolve() != clone:
            continue
        try:
            project = matching_project(projects, clone)
            if project is None:
                if check:
                    print(f"T3 sync needed: {clone.relative_to(root)}")
                    result = max(result, 1)
                else:
                    project = register(call, clone)
            if sync_overrides(root, call, environment, read_servers(call), clone, project, servers,
                              check=check):
                result = max(result, 1)
        except Exception as error:
            detail = str(error) if isinstance(error, T3Error) else "T3 project or MCP operation failed"
            print(f"T3 sync: {clone.relative_to(root)}: {detail}", file=sys.stderr)
            result = 2
    return result


def read_workflow_definitions(endpoint: str, token: str) -> dict:
    try:
        from websockets.exceptions import WebSocketException
        from websockets.sync.client import connect
    except ImportError:
        raise T3Error("install websockets>=15,<16 to verify the T3 workflow directory") from None

    url = urlsplit(endpoint)
    scheme = "wss" if url.scheme == "https" else "ws"
    try:
        with connect(f"{scheme}://{url.netloc}/ws?orchestrationProtocol=2",
                     additional_headers={"Authorization": f"Bearer {token}"},
                     proxy=None, open_timeout=10, close_timeout=1) as socket:
            socket.send(json.dumps({
                "_tag": "Request", "id": "1", "tag": "workflows.getDefinition",
                "payload": {}, "headers": [],
            }))
            response = json.loads(socket.recv(timeout=10))
        if isinstance(response, list):
            response, = response
        if response["_tag"] != "Exit" or str(response["requestId"]) != "1":
            raise ValueError
        result = response["exit"]
        if result["_tag"] != "Success" or not isinstance(result["value"], dict):
            raise ValueError
        return result["value"]
    except (KeyError, OSError, TypeError, ValueError, WebSocketException):
        raise T3Error("could not read the T3 workflow directory from the server") from None


def check_workflow_directory_path(directory: Path) -> None:
    if not directory.is_absolute() or ".." in directory.parts:
        raise T3Error("T3 workflow directory must be an absolute path without parent traversal")
    anchor = Path(directory.anchor)
    installation_directory(anchor, str(directory.relative_to(anchor)))


def workflow_directory(root: Path, environment: str, *, required: bool) -> Path | None:
    if not required and not os.environ.get(CONNECTION_FILE):
        return None
    config = read_connection(root)
    token = config.get("workflowReadToken")
    if token is None and not required:
        return None
    if not valid_token(token) or token == config["accessToken"]:
        raise T3Error("set a separate workflowReadToken in the private T3 connection file to verify the workflow directory")
    if config["environmentId"] != environment:
        raise T3Error("T3 workflow directory lookup belongs to a different environment")
    definition = read_workflow_definitions(config["url"], token)
    if definition.get("single") is True:
        raise T3Error("T3 single-file workflow mode is unsupported")
    path = definition.get("directory")
    if definition.get("single") is not False or not isinstance(path, str):
        raise T3Error("T3 did not report a workflow directory")
    directory = Path(path)
    check_workflow_directory_path(directory)
    if not directory.is_dir():
        raise T3Error("T3 did not report an accessible absolute workflow directory")
    return directory


def workflow_locations(base: Path, environment: str) -> Path:
    return installation_directory(base, f".ai-skills/workflow-locations/{digest(environment)}")


def recorded_workflow_directories(locations: Path) -> set[Path]:
    directories = set()
    for marker in locations.iterdir():
        entry = read_entry(marker)
        if entry is None:
            continue
        if not isinstance(entry.content, bytes):
            raise T3Error(f"invalid workflow directory marker: {marker}")
        directory = Path(os.fsdecode(entry.content))
        if (not directory.is_absolute() or entry.content != os.fsencode(directory)
                or marker.name != digest(str(directory))):
            raise T3Error(f"invalid workflow directory marker: {marker}")
        try:
            check_workflow_directory_path(directory)
        except ValueError as error:
            raise T3Error(f"recorded workflow directory is inaccessible or changed: {directory}") from error
        directories.add(directory)
    return directories


def sync_environment(root: Path, projects: dict[Path, dict], environment: str, call: T3Call,
                     *, check: bool) -> int:
    result = sync_projects(root, {clone: selected["mcps"] for clone, selected in projects.items()},
                           environment, call, check=check)
    base = Path(os.environ.get("T3CODE_HOME") or Path.home() / ".t3").expanduser().resolve()
    try:
        locations = workflow_locations(base, environment)
        verified = locations.with_suffix(".verified")
        verification = b"workflow directory verified\n"
        initialized = read_owned_output(verified, fingerprint(verification)) is not None
        previous = recorded_workflow_directories(locations) if locations.is_dir() else set()
        home_receipt = base / ".ai-skills" / f"{digest(environment)}.json"
        home_entry = read_entry(home_receipt)
        required = not initialized or bool(previous) or home_entry is not None or any(
            selected["workflows"] for selected in projects.values()
        )
        directory = workflow_directory(root, environment, required=required)
        if directory is None:
            return result

        home_directories = {base, base / "workflows"}
        if home_entry is not None and previous.isdisjoint(home_directories):
            owned, _ = load_receipt(home_receipt, home_entry)
            candidates = {location for location in home_directories
                          if any(os.path.lexists(location / name) for name in owned)}
            if len(candidates) > 1:
                raise T3Error(f"ambiguous workflow ownership receipt: {home_receipt}")
            previous.update(candidates or {base if directory == base else base / "workflows"})
        stale = previous - {directory}
        # The home directory itself and its default workflow subdirectory share a receipt.
        if directory in home_directories and (shared := stale & home_directories):
            old_directory, = shared
            cleanup = sync_workflows(root, base, environment, {}, directory=old_directory,
                                     check=check, call=call, retired=True)
            if check and cleanup:
                return max(result, cleanup)
            if read_entry(home_receipt) is not None:
                raise T3Error(f"unfinished workflows still use the shared ownership receipt: {old_directory}")
            stale.remove(old_directory)
        workflows = sync_workflows(root, base, environment, projects, directory=directory, check=check, call=call)
        for old_directory in sorted(stale):
            cleanup = sync_workflows(root, base, environment, {}, directory=old_directory,
                                     check=check, call=call, retired=True)
            workflows = max(workflows, cleanup)
        if not initialized:
            if check:
                workflows = 1
            else:
                apply_install(base, [Change(verified, None, verification)])
    except (OSError, ValueError) as error:
        print(f"T3 workflow sync: {error}", file=sys.stderr)
        return 2
    return max(result, workflows)


def sync_workflows(root: Path, base: Path, environment: str, projects: dict[Path, dict],
                   *, directory: Path, check: bool, call: T3Call | None = None,
                   retired: bool = False) -> int:
    check_workflow_directory_path(directory)
    names = {name + ".ts" for clone, selected in projects.items()
             if clone.is_dir() and clone.resolve() == clone for name in selected["workflows"]}
    installation_root = base if directory == base / "workflows" else directory
    installation_directory(installation_root, str(directory.relative_to(installation_root)))
    receipt = installation_directory(installation_root, ".ai-skills") / f"{digest(environment)}.json"
    marker = workflow_locations(base, environment) / digest(str(directory))
    marker_content = os.fsencode(directory)
    marker_fingerprint = fingerprint(marker_content)
    try:
        lock = os.open(installation_root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        if not retired or directory.resolve() != directory or os.path.lexists(directory):
            raise
        registered = read_owned_output(marker, marker_fingerprint)
        if check:
            return int(registered is not None)
        if registered is not None:
            apply_install(base, [Change(marker, registered, None)])
        return 0
    try:
        fcntl.flock(lock, fcntl.LOCK_SH if check else fcntl.LOCK_EX)
        entry = read_entry(receipt)
        owned, _ = load_receipt(receipt, entry)
        registered = read_owned_output(marker, marker_fingerprint)
        changes = []
        connection = os.environ.get(CONNECTION_FILE)
        binding = json.dumps({
            "python": sys.executable,
            "args": ["-I", "-B", "-c", WORKFLOW_COMMAND, str(root), str(base), environment],
            "connection": str(Path(connection).expanduser().resolve()) if connection else None,
        })
        for name in sorted(names | owned.keys()):
            if not name.endswith(".ts") or not workspace.IDENTIFIER.fullmatch(name):
                raise T3Error("invalid workflow name in installation receipt")
            target = directory / name
            before = read_owned_output(target, owned.get(name))
            if name in names:
                source = (root / "workflows" / name).read_text(encoding="utf-8")
                content = source.replace(WORKFLOW_INSTALLATION, binding).encode("utf-8")
                owned[name] = fingerprint(content)
            else:
                if before is not None and (call is None or unfinished_workflow(call, name[:-3])):
                    continue
                content = None
                owned.pop(name)
            plan_change(changes, target, before, content)
        if owned:
            plan_receipt(receipt, entry, owned, {}, changes)
        else:
            plan_change(changes, receipt, entry, None)
        if check:
            marker_drift = (registered is not None) != bool(owned)
            return int(bool(changes) or marker_drift)
        # Keep cleanup discoverable even if publication or removal stops between the two roots.
        if registered is None and (entry is not None or owned):
            apply_install(base, [Change(marker, None, marker_content)])
            registered = read_owned_output(marker, marker_fingerprint)
        apply_install(installation_root, changes)
        if registered is not None and not owned:
            apply_install(base, [Change(marker, registered, None)])
        return 0
    finally:
        os.close(lock)


def unfinished_workflow(call: T3Call, name: str) -> bool:
    try:
        for status in ("running", "waiting", "paused"):
            args = {"action": "list", "status": status, "limit": 100}
            cursors = set()
            while True:
                page = call("t3_workflow", args)
                runs, more = page["runs"], page["more"]
                if not isinstance(runs, list) or type(more) is not bool:
                    raise ValueError
                if any(run["workflow"] == name for run in runs):
                    return True
                if not more:
                    break
                cursor = runs[-1]["runId"]
                if not isinstance(cursor, str) or not cursor or cursor in cursors:
                    raise ValueError
                cursors.add(cursor)
                args["before"] = cursor
        return False
    except (IndexError, KeyError, OSError, TypeError, ValueError):
        raise T3Error("cannot verify unfinished workflow runs") from None


def provider_configuration(base: Path, instance: str | None, project: str) -> tuple[str, dict]:
    default = {"driver": instance} if instance in {"claudeAgent", "codex"} else {}
    try:
        try:
            settings = json.loads((base / "userdata/settings.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            settings = {}
        provider = settings.get("providerInstances", {}).get(instance, default)
        config = provider.get("config", {})
        project_instances = settings.get("projectSettingsOverrides", {}).get(project, {}).get("providerInstances", {})
        driver = provider["driver"]
        if (driver not in {"claudeAgent", "codex"}
                or not project_instances.get(instance, {}).get("enabled", True)
                or not provider.get("enabled", True) or not config.get("enabled", True)
                or provider.get("environment") or config.get("shadowHomePath")):
            raise ValueError
        return driver, config
    except (AttributeError, KeyError, OSError, TypeError, ValueError):
        raise T3Error("unsupported or unverifiable workflow provider instance") from None


def provider_cli(driver: str, config: dict) -> tuple[str, str, tuple[str, ...]]:
    binary = "codex" if driver == "codex" else "claude"
    launch = config.get("launchArgs", "")
    if driver == "codex":
        launch = os.environ.get("T3CODE_CODEX_LAUNCH_ARGS", "").strip() or launch
    home = os.path.expanduser(config.get("homePath", "").strip())
    if home and not Path(home).is_absolute():
        raise T3Error("provider home must be absolute")
    return os.path.expanduser(config.get("binaryPath") or binary), home, tuple(shlex.split(launch))


def provider_model(driver: str, config: dict, checkout: Path, name: str) -> str:
    if driver != "codex" or name not in CODEX_FAMILIES:
        return name
    try:
        binary, home, args = provider_cli(driver, config)
        return codex_model(name, binary=binary, home=home, args=args, cwd=checkout)
    except ValueError as error:
        raise T3Error(str(error)) from None


def provider_plugins(base: Path, instance: str | None, checkout: Path, project: str) -> set[str] | None:
    """Read enabled plugins from the selected provider's own CLI."""
    try:
        driver, config = provider_configuration(base, instance, project)
        binary, home, launch_args = provider_cli(driver, config)
        home_variable, id_field = {
            "claudeAgent": ("CLAUDE_CONFIG_DIR", "id"),
            "codex": ("CODEX_HOME", "pluginId"),
        }[driver]
        if launch_args and driver != "codex":
            return None
        env = os.environ.copy()
        env.pop(CONNECTION_FILE, None)
        if home:
            env[home_variable] = home
        args = [binary]
        if driver == "codex":
            # The plugin command accepts config overrides after its subcommand.
            args.extend(["plugin", "list", "--json", *launch_args])
        else:
            args.extend(["plugin", "list", "--json"])
        def inventory_command(command: list[str], timeout: int):
            return subprocess.run(command, cwd=checkout, env=env, capture_output=True, check=True,
                                  text=True, timeout=timeout)

        try:
            result = inventory_command(args, 15)
        except subprocess.TimeoutExpired:
            if driver != "codex":
                raise
            result = inventory_command([*args, "--marketplace", "openai-curated"], 5)
        inventory = json.loads(result.stdout)
        if driver == "codex":
            inventory = inventory["installed"]
        if not isinstance(inventory, list):
            return None
        enabled = set()
        for item in inventory:
            if not isinstance(item[id_field], str) or type(item["enabled"]) is not bool:
                return None
            if item["enabled"]:
                enabled.add(item[id_field])
        return enabled
    except (AttributeError, KeyError, OSError, TypeError, ValueError, subprocess.SubprocessError):
        return None


MODEL_OPTIONS = {
    "codex": ("codex", "model_reasoning_effort", "reasoningEffort",
              {"none", "minimal", "low", "medium", "high", "xhigh"}),
    "claudeAgent": ("claude", "effort", "effort", {"low", "medium", "high", "max"}),
}


def workflow_model(instance: str, driver: str, model: str, effort: str | None = None) -> dict:
    _, _, option, efforts = MODEL_OPTIONS[driver]
    if (not model or (effort is not None and effort not in efforts)
            or (driver == "codex" and (model in {"haiku", "sonnet", "opus", "fable", "inherit"}
                                      or model.startswith("claude-")))
            or (driver == "claudeAgent" and (model.startswith("gpt-") or model in CODEX_FAMILIES))):
        raise T3Error("unsupported model or effort for the selected workflow provider")
    selection = {"instanceId": instance, "model": model}
    if effort is not None:
        selection["options"] = [{"id": option, "value": effort}]
    return selection


def checkout_preloads(agent, harness: str, checkout: Path, catalog: dict[str, Path],
                      inherited: dict[str, Path] | None = None) -> list[Path]:
    names = sorted(workspace.provider_preloads(agent, harness))
    if not names:
        return []
    directory = installation_directory(checkout, ".agents/skills" if harness == "codex" else ".claude/skills")
    paths = []
    for name in names:
        link = (inherited or {}).get(name, directory / name)
        if not link.is_symlink() or link.resolve() != catalog[name].resolve():
            scope = "workspace" if name in (inherited or {}) else "checkout-local"
            raise T3Error(f"{agent.agent_id} requires {scope} preload {name}; run scripts/sync")
        paths.append(link / "SKILL.md")
    return paths


def workflow_eligibility(root: Path, base: Path, call: T3Call, name: str, project: str,
                         checkout: Path, instance: str | None, roles: list[str],
                         *, branch_review_instance: str | None = None,
                         codex_families: tuple[str, ...] = (),
                         required_plugins: tuple[str, ...] = (),
                         model: str | None = None, branch_review_model: str | None = None,
                         branch_review_effort: str | None = None) -> dict[str, str]:
    checkout = canonical_t3_path(checkout)
    workspaces = installation_directory(root, "workspaces")
    if not checkout.is_relative_to(workspaces):
        raise T3Error("checkout is outside the managed workspaces")
    parts = checkout.relative_to(workspaces).parts
    if len(parts) < 3:
        raise T3Error("checkout is not a managed project or worktree")
    directory, project_name = workspaces / parts[0], parts[2]
    if not is_workspace_checkout(directory, checkout):
        raise T3Error("checkout is not a managed project or worktree")
    clone = directory / "projects" / project_name
    if not has_head_commit(clone):
        raise T3Error("project must have a HEAD commit before using T3 workflows")
    registered = matching_project(project_index(call), clone)
    if registered is None or registered["id"] != project:
        raise T3Error("checkout does not match the registered project")
    config_source = workspace.load_workspace(directory / "workspace.yml")
    selected = workspace.resolve(config_source, project_name)
    if name not in selected["workflows"]:
        raise T3Error(f"project does not select workflow {name}")

    agents = {agent.agent_id: agent for agent in workspace.load_agents()} if roles else {}
    catalog = workspace.skill_catalog(root) if roles else {}
    skills = sorted(set(selected["skills"]) & catalog.keys())
    for role in roles:
        if role not in selected["agents"] or role not in agents:
            raise T3Error(f"project does not select role {role}")
        try:
            workspace.validate_preloads(agents[role], skills)
        except ValueError as error:
            raise T3Error(str(error)) from None

    if instance is None:
        default = registered.get("defaultModelSelection") or {}
        instance = default.get("instanceId") or default.get("provider")

    model_facts = {}
    preloads = {}
    if roles:
        driver, config = provider_configuration(base, instance, project)

        def resolve(name: str) -> str:
            return provider_model(driver, config, checkout, name)

        harness, effort_key, _, _ = MODEL_OPTIONS[driver]
        selections = {}
        inherited = {}
        if config_source.get("discovery") == "workspace":
            folder = installation_directory(directory, ".agents/skills" if harness == "codex" else ".claude/skills")
            inherited = {key: folder / key for key in config_source.get("skills", [])}
        for role in roles:
            preloads[role] = checkout_preloads(agents[role], harness, checkout, catalog, inherited)
            settings = getattr(agents[role], harness)
            selections[role] = workflow_model(instance, driver, resolve(settings.get("model", "")),
                                              settings.get(effort_key))
        if model is not None:
            selections["workflowOverride"] = workflow_model(instance, driver, resolve(model))
        if branch_review_instance is not None:
            review_driver, review_config = provider_configuration(base, branch_review_instance, project)
            selections["branch-reviewer"] = workflow_model(
                branch_review_instance, review_driver,
                provider_model(review_driver, review_config, checkout, branch_review_model or ""),
                branch_review_effort,
            )
        model_facts = {"instance": instance, "driver": driver, "models": json.dumps(selections)}

        if driver == "codex" and codex_families and model is None:
            model_facts["codexFamilies"] = json.dumps({name: resolve(name) for name in codex_families})

    plugins = set(selected["required_plugins"]) | set(required_plugins)
    if plugins:
        instances = dict.fromkeys((instance, branch_review_instance) if branch_review_instance else (instance,))
        for provider in instances:
            label = f" on provider {provider}" if provider else " on the project default provider"
            inventory = provider_plugins(base, provider, checkout, project)
            if inventory is None:
                raise T3Error(f"unverifiable provider plugins: {', '.join(sorted(plugins))}{label}")
            missing = plugins - (inventory | {key.split("@", 1)[0] for key in inventory})
            if missing:
                raise T3Error(f"missing provider plugins: {', '.join(sorted(missing))}{label}")
    prompts = {}
    for role in roles:
        body = read_agent_body(agents[role]).strip()
        if preloads[role]:
            body += "\n\nRead these required checkout-local skills before starting:\n"
            body += "\n".join(f"- {path}" for path in preloads[role])
        prompts[role] = body
    return {
        **model_facts,
        "checkout": str(checkout),
        "worktree": "" if checkout == clone else str(checkout),
        **prompts,
    }


def workflow_main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("base", type=Path)
    parser.add_argument("environment")
    parser.add_argument("workflow")
    parser.add_argument("project")
    parser.add_argument("checkout", type=Path)
    parser.add_argument("--instance")
    parser.add_argument("--model")
    parser.add_argument("--codex-family", action="append", default=[])
    parser.add_argument("--branch-review-instance")
    parser.add_argument("--branch-review-model")
    parser.add_argument("--branch-review-effort")
    parser.add_argument("--role", action="append", default=[])
    args = parser.parse_args()
    root = workspace.repo_root()

    def eligible(environment: str, call: T3Call) -> dict[str, str]:
        if args.environment != environment:
            raise T3Error("workflow installation belongs to a different T3 environment")
        return workflow_eligibility(root, args.base, call, args.workflow, args.project, args.checkout,
                                    args.instance, args.role,
                                    codex_families=tuple(args.codex_family),
                                    model=args.model, branch_review_instance=args.branch_review_instance,
                                    branch_review_model=args.branch_review_model,
                                    branch_review_effort=args.branch_review_effort,
                                    required_plugins=("superpowers",) if args.workflow == "development" else ())

    try:
        print(json.dumps(with_client(root, eligible)))
    except T3Error as error:
        print(error, file=sys.stderr)
        return 2
    except (KeyError, OSError, TypeError, ValueError):
        print("could not resolve workflow eligibility from the installed workspace", file=sys.stderr)
        return 2
    return 0
