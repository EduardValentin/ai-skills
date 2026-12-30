import io
import json
import subprocess
from unittest.mock import MagicMock
from pathlib import Path

import pytest

from scripts import codex_workspace
from scripts.ai_skills_lib import checkouts
from scripts.ai_skills_lib.workspace import (
    check_workspaces,
    load_workspace,
    resolve,
    validate_workspace,
)
from scripts.codex_workspace import workspace_for
from scripts.sync_native_agents import NativeAgent


def test_codex_workspace_only_applies_to_verified_checkouts(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CODEX_HOME", str(home / ".codex"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home / ".claude"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    workspace = tmp_path / "workspaces" / "workspace"
    monkeypatch.setenv("AI_SKILLS_REPO", str(tmp_path))
    clone = workspace / "projects" / "app"
    clone.mkdir(parents=True)
    (workspace / "workspace.yml").write_text("{}\n")
    worktree = workspace / "worktrees" / "app" / "task"
    unrelated = tmp_path / "unrelated"

    def git(*args):
        subprocess.run(["git", "-c", "core.hooksPath=/dev/null", *args],
                       cwd=clone, check=True, capture_output=True)

    git("init", "-q")
    git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
        "commit", "-qm", "Initial commit", "--allow-empty")
    git("worktree", "add", "--detach", str(worktree))
    git("worktree", "add", "--detach", str(unrelated))
    sibling = worktree.with_name("a-sibling")
    git("worktree", "add", "--detach", str(sibling))
    real_git = checkouts.git

    def git_with_disappearing_sibling(path, *args, **kwargs):
        if path == sibling and args[-1] == "--git-common-dir":
            raise subprocess.CalledProcessError(128, ["git", *args])
        return real_git(path, *args, **kwargs)

    monkeypatch.setattr(checkouts, "git", git_with_disappearing_sibling)
    unregistered = worktree.with_name("unregistered")
    unregistered.mkdir()

    nested = clone / "src"
    nested.mkdir()
    assert workspace_for(clone, tmp_path) == workspace
    assert workspace_for(nested, tmp_path) == workspace
    assert workspace_for(worktree, tmp_path) == workspace
    assert workspace_for(unrelated, tmp_path) is None
    assert workspace_for(unregistered, tmp_path) is None
    git("init", "-q", str(nested))
    assert workspace_for(nested, tmp_path) is None
    (workspace / "workspace.yml").unlink()
    assert workspace_for(clone, tmp_path) is None


def test_project_additions_do_not_leak():
    cfg = {"skills": ["base"], "projects": {"app": {"skills": ["extra", "base"]}}}
    assert resolve(cfg, "app")["skills"] == ["base", "extra"]
    assert resolve(cfg, "infra")["skills"] == ["base"]


def test_selections_are_sorted_and_unique():
    fields = ("skills", "agents", "workflows", "required_plugins")
    cfg = {field: ["zeta", "alpha", "zeta"] for field in fields}
    cfg["projects"] = {"app with spaces": {field: ["beta", "alpha"] for field in fields}}
    assert resolve(cfg, "app with spaces") == {
        **{field: ["alpha", "beta", "zeta"] for field in fields},
        "mcps": {},
    }


def test_mcp_definitions_combine_by_name_and_common_fields():
    cfg = {
        "mcps": {"server": {"command": "run", "env": {"TOKEN": "${TOKEN}"}}, "zeta": {"command": "z"}},
        "projects": {
            "app": {"mcps": {"server": {"command": "run", "args": ["--quiet"]}, "alpha": {"command": "a"}}}
        },
    }
    selected = resolve(cfg, "app")["mcps"]
    assert list(selected) == ["alpha", "server", "zeta"]
    assert selected["server"] == {
        "command": "run",
        "env": {"TOKEN": "${TOKEN}"},
        "args": ["--quiet"],
    }
    selected["server"]["env"]["TOKEN"] = "changed"
    assert resolve(cfg, "infra")["mcps"]["server"]["env"] == {"TOKEN": "${TOKEN}"}


@pytest.mark.parametrize(
    "extra",
    [{"command": "other"}, {"url": "https://example.invalid"}, {"enabled": 1}],
)
def test_incompatible_mcp_definitions_fail(extra):
    cfg = {
        "mcps": {"server": {"command": "run", "enabled": True}},
        "projects": {"app": {"mcps": {"server": extra}}},
    }
    with pytest.raises(ValueError, match="MCP"):
        resolve(cfg, "app")


@pytest.mark.parametrize(
    "cfg",
    [
        {"skill": []},
        {"projects": {"app": {"projects": {}}}},
        {"agents": [42]},
        {"workflows": "development"},
        {"skills": ["other/skill"]},
        {"projects": {"..": {}}},
        {"projects": {"dir\\app": {}}},
        {"projects": {8: {}}},
        {"mcps": {"server": {"commands": []}}},
        {"mcps": {"../server": {"command": "run"}}},
    ],
)
def test_invalid_declarations_fail(cfg):
    with pytest.raises(ValueError):
        resolve(cfg, "app")


@pytest.mark.parametrize(
    "yaml_text",
    [
        "skills: []\nskills: [base]\n",
        "projects: {app: {skills: [], skills: [base]}}",
        "mcps: {server: {command: run, env: {TOKEN: one, TOKEN: two}}}",
        "!!python/object/apply:builtins.print [unexpected]",
        "[]",
    ],
)
def test_workspace_loader_rejects_invalid_yaml(tmp_path, yaml_text):
    path = tmp_path / "workspace.yml"
    path.write_text(yaml_text, encoding="utf-8")
    with pytest.raises(ValueError, match="workspace"):
        load_workspace(path)


def test_mcp_credential_references_are_kept():
    servers = {
        "local": {"command": "run", "env": {"API_KEY": "${APP_KEY}", "LOG_LEVEL": "debug"}},
        "remote": {
            "url": "https://example.invalid/mcp",
            "headers": {"Authorization": {"secretRef": "app-key", "prefix": "Bearer "}},
            "oauth": {"clientId": "public-client", "clientSecret": {"stored": True}},
        },
    }
    assert resolve({"mcps": servers}, "app")["mcps"] == servers


@pytest.mark.parametrize(
    "server",
    [
        {"command": "run", "env": {"API_KEY": "literal-credential"}},
        {"command": "run", "args": ["--token", "literal-credential"]},
        {"command": "run", "args": ["--api-key=literal-credential"]},
        {"command": "run", "args": ["--header", "Authorization: Bearer literal-credential"]},
        {"url": "https://example.invalid", "headers": {"Authorization": "Bearer literal-credential"}},
        {"url": "https://example.invalid", "headers": {"Cookie": "sid=literal-credential"}},
        {"url": "https://example.invalid", "oauth": {"clientId": "public", "clientSecret": "literal-credential"}},
        {"url": "https://user:literal-credential@example.invalid"},
        {"url": "https://example.invalid/mcp?access_token=literal-credential"},
        {"command": "run", "args": ["https://user:literal-credential@example.invalid"]},
        {"command": "run", "args": ["--endpoint", "https://example.invalid?access_token=literal-credential"]},
        {"command": "run", "args": ["--endpoint=https://user:literal-credential@example.invalid"]},
        {"command": "run", "args": ["--endpoint=https://example.invalid?mode=test&access_token=literal-credential"]},
        {"command": "run", "args": ["ht\ttps://literal-credential@example.invalid"]},
        {"command": "run", "args": ["--endpoint", "https:\n//user:literal-credential@example.invalid"]},
        {"command": "run", "args": ["--endpoint=\x01https://example.invalid?access_token=literal-credential"]},
        {"command": "run", "args": ["\u00a0https://user:literal-credential@example.invalid"]},
        {"command": "run", "args": ["--endpoint", "\u00a0https://user:literal-credential@example.invalid"]},
        {"command": "run", "args": ["--endpoint=\u00a0https://example.invalid?access_token=literal-credential"]},
        {"command": "run", "env": {"TOKEN": {"stored": False}}},
    ],
)
def test_mcp_rejects_literal_credentials_without_echoing_them(server):
    with pytest.raises(ValueError, match="credential") as error:
        resolve({"mcps": {"server": server}}, "app")
    assert "literal-credential" not in str(error.value)


@pytest.mark.parametrize(("transport", "field", "name", "url"), [
    ({"command": "run"}, "env", "DATABASE_URL",
     "postgresql://user:literal-credential@example.invalid/db"),
    ({"command": "run"}, "env", "PROXY", "https://example.invalid/?access_token=literal-credential"),
    ({"url": "https://example.invalid/mcp"}, "headers", "Referer",
     "\u00a0https:\n//user:literal-credential@example.invalid/"),
])
def test_mcp_url_values_reject_credentials_and_allow_references(transport, field, name, url):
    server = transport | {field: {name: url}}
    with pytest.raises(ValueError, match="credentials") as caught:
        resolve({"mcps": {"demo": server}}, None)
    assert "literal-credential" not in str(caught.value)

    server[field][name] = "${ENDPOINT_FROM_ENV}"
    assert resolve({"mcps": {"demo": server}}, None)["mcps"]["demo"] == server


def test_mcp_keeps_urls_without_credentials_in_arguments():
    args = [
        "https://example.invalid/mcp?mode=test",
        "--endpoint=https://example.invalid/mcp?mode=test",
        "--fallback",
        "ht\ttps://example.invalid/mcp?mode=test",
        "--mirror=\u00a0https://example.invalid/mcp?mode=test",
    ]
    config = {"mcps": {"server": {"command": "run", "args": args}}}
    assert resolve(config, "app")["mcps"]["server"]["args"] == args


@pytest.fixture
def catalog():
    agent = NativeAgent(
        agent_id="reviewer",
        source=Path("unused.md"),
        description="Fixture reviewer",
        groups=(),
        preload_skills=("base",),
        codex={"preload_skills": ["extra"]},
        claude={"skills": ["claude-skill"]},
    )
    return {
        "skill_ids": {"base", "extra", "claude-skill"},
        "agents": {"reviewer": agent},
        "workflow_names": {"development"},
    }


def test_validate_uses_effective_selections_for_missing_clone(catalog):
    cfg = {
        "skills": ["base"],
        "required_plugins": ["not-installed@marketplace"],
        "projects": {
            "missing-clone": {
                "agents": ["reviewer"],
                "skills": ["extra", "claude-skill"],
                "workflows": ["development"],
            },
        },
    }
    validate_workspace(cfg, **catalog)


@pytest.mark.parametrize(
    ("selection", "message"),
    [
        ({"skills": ["unknown"]}, "unknown skill"),
        ({"agents": ["unknown"]}, "unknown agent"),
        ({"workflows": ["unknown"]}, "unknown workflow"),
        ({"agents": ["reviewer"], "skills": ["base", "claude-skill"]}, "preload.*extra"),
        ({"agents": ["reviewer"], "skills": ["base", "extra"]}, "preload.*claude-skill"),
    ],
)
def test_validate_rejects_bad_selections_even_for_missing_clone(catalog, selection, message):
    with pytest.raises(ValueError, match=message):
        validate_workspace({"projects": {"missing-clone": selection}}, **catalog)


def test_workspace_check_includes_declarations_without_clones(tmp_path):
    workspace = tmp_path / "workspaces" / "explore"
    workspace.mkdir(parents=True)
    (workspace / "workspace.yml").write_text(
        "projects: {missing-clone: {skills: [unknown]}}", encoding="utf-8"
    )
    with pytest.raises(ValueError, match=r"workspace\.yml.*missing-clone.*unknown skill"):
        check_workspaces(tmp_path, [])


@pytest.mark.parametrize("endpoint", [
    "/mcp", "//example.invalid/mcp", "https:///mcp", "ftp://example.invalid/mcp",
    "https://example.invalid:bad/mcp", "https://example.invalid:65536/mcp",
    "https://example.invalid:0/mcp", "https://example.invalid:/mcp",
    "https://space here.invalid/mcp", "https://[::1]wrong/mcp",
])
def test_mcp_rejects_malformed_remote_endpoints(endpoint):
    with pytest.raises(ValueError, match="MCP url") as caught:
        resolve({"mcps": {"server": {"url": endpoint}}}, None)
    assert endpoint not in str(caught.value)


@pytest.mark.parametrize("endpoint", [
    "https://example.invalid/mcp", "http://127.0.0.1:8080/mcp", "http://[::1]:8080/mcp",
])
def test_mcp_accepts_absolute_http_endpoints(endpoint):
    server = {"url": endpoint}
    assert resolve({"mcps": {"server": server}}, None)["mcps"]["server"] == server


def test_endpoint_validation_does_not_change_command_argument_validation():
    server = {"command": "run", "args": ["/mcp", "file:///somewhere", "--socket=//server/path"]}
    assert resolve({"mcps": {"server": server}}, None)["mcps"]["server"] == server


@pytest.mark.parametrize("kind", ["regular", "empty", "symlink"])
def test_workspace_hook_output(tmp_path, monkeypatch, capsys, kind):
    fixture = tmp_path / "fixture.txt"
    fixture.write_text("   " if kind == "empty" else "sample guidance")
    path = fixture
    if kind == "symlink":
        path = tmp_path / "link"
        path.symlink_to(fixture)
    workspace = MagicMock()
    workspace.__truediv__.return_value = path
    monkeypatch.setattr(codex_workspace, "workspace_for", lambda cwd: workspace)
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"cwd": str(tmp_path)})))

    codex_workspace.main()

    output = capsys.readouterr().out
    if kind == "regular":
        payload = json.loads(output)["hookSpecificOutput"]
        assert payload["hookEventName"] == "SessionStart"
        assert payload["additionalContext"].endswith("sample guidance")
    else:
        assert output == ""
