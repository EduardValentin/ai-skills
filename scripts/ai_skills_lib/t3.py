"""Sync project registrations and project MCP overrides over T3's local MCP endpoint."""

from __future__ import annotations

import json
import logging
import os
import re
import stat
import sys
from collections.abc import Callable
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from typing import TypeVar
from urllib.parse import urlsplit

from .checkouts import T3Call, canonical_t3_path, t3_records
from .install import Change, Entry, apply_install, installation_directory, read_entry

CONNECTION_FILE = "AI_SKILLS_T3_CONNECTION"
Result = TypeVar("Result")


class T3Error(ValueError):
    """An operator-facing error containing no credentials or remote text."""


def connection_details(root: Path) -> tuple[str, str, str]:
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
        if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9._~+/=-]+", token):
            raise ValueError
    except (OSError, KeyError, TypeError, ValueError):
        raise T3Error("invalid private T3 connection file or non-loopback MCP endpoint") from None
    return endpoint, environment, token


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
            values = [*wanted.get("env", {}).values(), *wanted.get("headers", {}).values(),
                      wanted.get("oauth", {}).get("clientSecret")]
            if any(isinstance(value, dict) and "secretRef" in value for value in values):
                raise T3Error("T3 one-time secret references require an in-thread save")
            if existing is None and any(isinstance(value, dict) and "stored" in value for value in values):
                raise T3Error("MCP override has no owned stored secret to retain")
        target = server_view(wanted) if wanted is not None else None
        if target != existing:
            changes[name] = wanted
    return changes


def sync_overrides(root: Path, call: T3Call, environment: str, inherited: dict, clone: Path,
                   project: dict | None, desired: dict, *, check: bool) -> bool:
    if project is None:
        server_changes(inherited, {}, desired, {})
        if check:
            return True
        project = register(call, clone)
    project_id = project["id"]
    key = digest([environment, project_id, str(clone)])
    receipt = installation_directory(root, ".sync/t3") / f"{key}.json"
    entry = read_entry(receipt)
    if entry is not None and not isinstance(entry.content, bytes):
        raise T3Error("invalid T3 MCP ownership receipt")
    owned = json.loads(entry.content) if entry is not None else {}
    if not isinstance(owned, dict) or not all(
        isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) for value in owned.values()
    ):
        raise T3Error("invalid T3 MCP ownership receipt")
    current = read_servers(call, projectId=project_id)
    changes = server_changes(inherited, current, desired, owned)
    stale = owned.keys() - (current.keys() | desired.keys())
    if check:
        return bool(changes or stale)

    for name, server in changes.items():
        verified = call("t3_project_read", {"projectId": project_id})
        if (verified["id"] != project_id or canonical_t3_path(verified["workspaceRoot"]) != clone
                or verified.get("archivedAt") is not None):
            raise T3Error("T3 project identity changed before MCP update")
        if (read_servers(call).get(name) != inherited.get(name)
                or read_servers(call, projectId=project_id).get(name) != current.get(name)):
            raise T3Error("MCP server changed before update")
        updated = call("t3_mcp_server_update", {"projectId": project_id, "name": name, "server": server})
        expected = server_view(server) if server is not None else None
        if updated["servers"].get(name) != expected:
            raise T3Error("T3 did not confirm the requested MCP override")
        if server is None:
            owned.pop(name)
        else:
            owned[name] = digest(expected)
        entry = save_receipt(root, receipt, entry, owned)
    if stale:
        for name in stale:
            del owned[name]
        save_receipt(root, receipt, entry, owned)
    return False


def save_receipt(root: Path, path: Path, entry: Entry | None, owned: dict) -> Entry | None:
    content = (json.dumps(owned, sort_keys=True) + "\n").encode() if owned else None
    apply_install(root, [Change(path, entry, content)])
    return read_entry(path)


def sync_projects(root: Path, desired: dict[Path, dict], environment: str, call: T3Call,
                  *, check: bool) -> int:
    result = 0
    projects = project_index(call)
    inherited = read_servers(call)
    for clone, servers in desired.items():
        if clone.is_symlink() or not clone.is_dir() or clone.resolve() != clone:
            continue
        try:
            project = matching_project(projects, clone)
            if sync_overrides(root, call, environment, inherited, clone, project, servers, check=check):
                print(f"T3 sync needed: {clone.relative_to(root)}")
                result = max(result, 1)
        except Exception as error:
            detail = str(error) if isinstance(error, T3Error) else "T3 project or MCP operation failed"
            print(f"T3 sync: {clone.relative_to(root)}: {detail}", file=sys.stderr)
            result = 2
    return result
