from __future__ import annotations

import json
import shutil
from copy import deepcopy

import pytest

from scripts.ai_skills_lib import checkouts, t3, workspace
from tests.test_workspace_sync import SKILL, checkout


class FakeT3:
    def __init__(self):
        self.projects = []
        self.environment = {}
        self.overrides = {}
        self.threads = [{"threadId": "keep-this-thread"}]
        self.calls = []
        self.deny = False
        self.lose_create = False

    def add_project(self, path, *, archived=False):
        project_id = str(len(self.projects) + 1)
        self.projects.append(dict(id=project_id, title="app", workspaceRoot=str(path),
                                  archivedAt="2026-01-01T00:00:00Z" if archived else None))
        self.overrides[project_id] = {}
        return project_id

    def __call__(self, tool, args):
        self.calls.append((tool, deepcopy(args)))
        if tool == "t3_project_list":
            cursor = args.get("cursor", 0)
            return deepcopy(dict(projects=self.projects[cursor:cursor + 1],
                                 nextCursor=cursor + 1 if cursor + 1 < len(self.projects) else None))
        if tool == "t3_project_read":
            return deepcopy(next(p for p in self.projects if p["id"] == args["projectId"]))
        if tool == "t3_mcp_servers_read":
            servers = self.overrides[args["projectId"]] if "projectId" in args else self.environment
            return {"servers": deepcopy(servers)}
        if self.deny:
            raise OSError("denied: fixture-bearer-secret")
        if tool == "t3_project_create":
            project_id = self.add_project(args["workspaceRoot"])
            self.projects[-1]["title"] = args["title"]
            if self.lose_create:
                self.lose_create = False
                raise TimeoutError("write reply lost")
            return deepcopy(self.projects[-1])
        if tool == "t3_mcp_server_update":
            servers = self.overrides[args["projectId"]]
            server = args["server"]
            if server is None:
                servers.pop(args["name"])
            else:
                defaults = {"enabled": True}
                if "command" in server:
                    defaults.update(args=[], env={})
                if "url" in server:
                    defaults.update(headers={})
                servers[args["name"]] = defaults | deepcopy(server)
            return {"servers": deepcopy(servers)}
        raise AssertionError(tool)

    @property
    def writes(self):
        return [call for call in self.calls if call[0] in {"t3_project_create", "t3_mcp_server_update"}]


def sync(root, client, projects, *, check=False):
    return t3.sync_projects(root, projects, "fixture-environment", client, check=check)


def test_paginates_and_matches_canonical_path_despite_duplicate_titles(tmp_path):
    client = FakeT3()
    clone = tmp_path / "app"
    clone.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(clone, target_is_directory=True)
    client.add_project(tmp_path / "other")
    project = client.add_project(alias)
    assert sync(tmp_path, client, {clone: {}}) == 0
    assert client.writes == []
    assert ("t3_mcp_servers_read", {"projectId": project}) in client.calls
    assert ("t3_project_list", {"cursor": 1}) in client.calls


@pytest.mark.parametrize("ambiguous", [False, True])
def test_archived_and_ambiguous_projects_are_reported(tmp_path, capsys, ambiguous):
    client = FakeT3()
    client.add_project(tmp_path, archived=not ambiguous)
    if ambiguous:
        client.add_project(tmp_path)
    assert sync(tmp_path, client, {tmp_path: {}}) == 2
    assert ("ambiguous" if ambiguous else "archived") in capsys.readouterr().err
    assert client.writes == []


def test_relist_after_lost_create_read_only_check_and_repeat(tmp_path):
    client = FakeT3()
    client.lose_create = True
    clone = tmp_path / "app"
    clone.mkdir()
    threads = deepcopy(client.threads)
    projects = {clone: {}, tmp_path / "missing": {}}
    assert sync(tmp_path, client, projects, check=True) == 1
    assert client.writes == []
    assert not (tmp_path / ".sync").exists()
    assert sync(tmp_path, client, projects) == 0
    assert sync(tmp_path, client, projects) == 0
    assert sync(tmp_path, client, projects, check=True) == 0
    assert client.writes == [("t3_project_create", {"workspaceRoot": str(clone), "title": "app"})]
    assert len(client.projects) == 1
    assert client.threads == threads


def test_denied_t3_writes_leave_local_install_and_redact_error(checkout, monkeypatch, capsys):
    root, selected, app, _ = checkout
    (selected / "workspace.yml").write_text("skills: [demo]\nprojects: {missing: {}}\n")
    base = root.parent / "isolated-t3"
    watched = base / "workflows"
    watched.mkdir(parents=True)
    monkeypatch.setenv("T3CODE_HOME", str(base))
    workflow_connection(root, monkeypatch, read_token=False)
    client = FakeT3()
    client.deny = True
    monkeypatch.setattr(t3, "with_client", lambda root, action: action("fixture", client))
    assert workspace.sync_main(["t3"]) == 2
    assert (app / SKILL).is_symlink()
    captured = capsys.readouterr()
    assert "Local sync: OK" in captured.out
    assert "T3 sync: failed" in captured.err
    assert "fixture-bearer-secret" not in captured.out + captured.err
    client.deny = False
    monkeypatch.setattr(t3, "read_workflow_definitions",
                        lambda *args: {"directory": str(watched), "single": False})
    workflow_connection(root, monkeypatch)
    assert workspace.sync_main(["t3"]) == 0
    workflow_connection(root, monkeypatch, read_token=False)
    assert workspace.sync_main(["t3", "--check"]) == 0
    assert len(client.projects) == 2


@pytest.mark.parametrize("scope", ["environment", "project"])
def test_same_name_unmanaged_server_is_conflict_even_if_equal(tmp_path, capsys, scope):
    client = FakeT3()
    project = client.add_project(tmp_path)
    desired = {"command": "demo", "env": {"TOKEN": "${DEMO_TOKEN}"}}
    servers = client.environment if scope == "environment" else client.overrides[project]
    servers["demo"] = {"enabled": True, "args": [], **desired}
    servers["unrelated"] = {"env": {"TOKEN": "private-value"}}
    assert sync(tmp_path, client, {tmp_path: {"demo": desired}}) == 2
    captured = capsys.readouterr()
    assert "unmanaged" in captured.err
    assert "private-value" not in captured.out + captured.err
    assert client.writes == []


@pytest.mark.parametrize("check", [False, True])
def test_mcp_creation_is_manual_and_redacted(tmp_path, capsys, check):
    client = FakeT3()
    clone = tmp_path / "app"
    clone.mkdir()
    client.environment["inherited"] = {"command": "base", "env": {"TOKEN": {"stored": True}}}
    projects = {clone: {"demo": {"command": "private-command", "env": {"TOKEN": "${DEMO_TOKEN}"}},
                        "inherited": {"enabled": False}}}
    assert sync(tmp_path, client, projects, check=check) == 1
    assert not (tmp_path / ".sync").exists()
    assert client.writes == ([] if check else [
        ("t3_project_create", {"workspaceRoot": str(clone), "title": "app"}),
    ])
    assert all(not value for value in client.overrides.values())
    output = capsys.readouterr().out
    assert "create demo" in output and "create inherited" in output
    assert "conditional writes" in output
    assert "private-command" not in output and "DEMO_TOKEN" not in output


@pytest.mark.parametrize("endpoint", [
    "https://example.test:1234/mcp", "http://127.0.0.1:1234/mcp?a=1",
    "http://user@127.0.0.1:1234/mcp", "http://127.0.0.1:1234/other",
])
def test_connection_file_rejects_non_bound_endpoints(tmp_path, monkeypatch, endpoint):
    config = tmp_path / "connection.json"
    config.write_text(json.dumps({"url": endpoint, "environmentId": "fixture",
                                 "accessToken": "fixture-credential"}))
    config.chmod(0o600)
    monkeypatch.setenv(t3.CONNECTION_FILE, str(config))
    with pytest.raises(t3.T3Error, match="non-loopback MCP endpoint") as caught:
        t3.connection_details(tmp_path / "checkout")
    assert "fixture-credential" not in str(caught.value)


def test_connection_file_requires_external_private_file(tmp_path, monkeypatch):
    config = tmp_path / "connection.json"
    endpoint = "http://127.0.0.1:1234/mcp"
    config.write_text(json.dumps({"url": endpoint, "environmentId": "fixture",
                                 "accessToken": "fixture-credential"}))
    monkeypatch.setenv(t3.CONNECTION_FILE, str(config))
    config.chmod(0o644)
    with pytest.raises(t3.T3Error):
        t3.connection_details(tmp_path / "checkout")
    config.chmod(0o600)
    with pytest.raises(t3.T3Error):
        t3.connection_details(tmp_path)
    assert t3.connection_details(tmp_path / "checkout") == (endpoint, "fixture", "fixture-credential")


@pytest.mark.parametrize("direct_registration", [False, True])
def test_worktree_remove_uses_configured_client_and_blocks_active_thread(
    checkout, monkeypatch, capsys, direct_registration
):
    _, _, app, linked = checkout
    client = FakeT3()
    parent = client.add_project(app)
    project = client.add_project(linked) if direct_registration else parent
    calls = []

    def call(tool, args):
        calls.append((tool, args))
        if tool == "t3_thread_list":
            threads = [{"projectId": project, "threadId": "child"}] if args["projectId"] == project else []
            return {"threads": threads, "nextCursor": None, "total": len(threads)}
        if tool == "t3_thread_read":
            return {"thread": {"projectId": project, "threadId": "child", "status": "running",
                               "settled": False, "worktreePath": None if direct_registration else str(linked)}}
        return client(tool, args)

    monkeypatch.setenv(t3.CONNECTION_FILE, "/private/fixture/connection.json")
    monkeypatch.setattr(t3, "with_client", lambda root, action: action("fixture", call))
    args = ["remove", "demo", "app", "fix"]
    assert checkouts.worktree_main([*args, "--confirm-standalone-idle"]) == 2
    assert "--confirm-no-external-sessions" in capsys.readouterr().err
    assert not calls
    assert checkouts.worktree_main([*args, "--confirm-no-external-sessions"]) == 2
    assert "an active T3 session" in capsys.readouterr().err
    assert ("t3_thread_list", {"includeSubagents": True, "projectId": project}) in calls
    assert linked.is_dir()
    assert client.writes == []

    def unavailable(*_):
        raise t3.T3Error("unavailable")

    monkeypatch.setattr(t3, "with_client", unavailable)
    assert checkouts.worktree_main([*args, "--confirm-no-external-sessions"]) == 2
    assert "T3 activity is unknown" in capsys.readouterr().err
    assert linked.is_dir()


def test_invalid_pagination_prevents_all_mutation(tmp_path):
    client = FakeT3()
    clone = tmp_path / "app"
    clone.mkdir()

    def call(tool, args):
        if tool == "t3_project_list":
            return {"projects": [], "nextCursor": 1}
        return client(tool, args)

    with pytest.raises(ValueError, match="invalid T3 pagination"):
        sync(tmp_path, call, {clone: {}})
    assert client.writes == []


@pytest.mark.parametrize("action", ["create", "update", "remove"])
def test_mcp_drift_never_uses_unconditional_writes(tmp_path, capsys, action):
    client = FakeT3()
    project = client.add_project(tmp_path)
    overrides = client.overrides[project]
    if action != "create":
        original = {"enabled": True, "command": "old", "args": [], "env": {}}
        overrides["demo"] = original
        folder = tmp_path / ".sync/t3"
        folder.mkdir(parents=True)
        receipt = folder / f'{t3.digest(["fixture-environment", project, str(tmp_path)])}.json'
        receipt.write_text(json.dumps({"demo": t3.digest(original)}))
    desired = {} if action == "remove" else {"demo": {"command": "requested"}}

    concurrent = {"command": "operator-edit"}

    def call(tool, args):
        result = client(tool, args)
        if tool == "t3_mcp_servers_read" and "projectId" in args:
            overrides["demo"] = concurrent
        return result

    assert sync(tmp_path, call, {tmp_path: desired}) == 1
    assert client.writes == []
    assert overrides["demo"] == concurrent
    assert f"{action} demo" in capsys.readouterr().out
    if action != "create":
        assert json.loads(receipt.read_text()) == {"demo": t3.digest(original)}


@pytest.fixture
def workflow_setup(checkout):
    root, selected, app, linked = checkout
    base = root.parent / "isolated-t3"
    base.mkdir()
    source = root / "workflows/development.ts"
    source.parent.mkdir()
    source.write_text('export const binding = "__AI_SKILLS_INSTALLATION__";\n')
    (selected / "workspace.yml").write_text(
        "skills: [demo]\nprojects:\n"
        "  app: {workflows: [development], agents: [helper]}\n"
    )
    client = FakeT3()
    project = client.add_project(app)
    return root, selected, app, linked, base, client, project


def test_sync_installs_a_shared_workflow_once_and_preserves_unmanaged_files(workflow_setup):
    root, selected, app, _, base, _, _ = workflow_setup
    (selected / "workspace.yml").write_text("workflows: [development]\n")
    projects = {}
    workspace.plan_repositories(root, projects)
    assert set(projects) == {app, selected / "projects/infra"}
    installed = base / "workflows/development.ts"
    installed.parent.mkdir()
    unrelated = installed.with_name("personal.ts")
    unrelated.write_text("personal")
    assert t3.sync_workflows(root, base, "fixture", projects, directory=base / "workflows", check=True) == 1
    assert not installed.exists()
    assert t3.sync_workflows(root, base, "fixture", projects, directory=base / "workflows", check=False) == 0
    content = installed.read_text()
    assert str(root) in content
    inode = installed.stat().st_ino
    assert t3.sync_workflows(root, base, "fixture", projects, directory=base / "workflows", check=True) == 0
    assert t3.sync_workflows(root, base, "fixture", projects, directory=base / "workflows", check=False) == 0
    assert installed.stat().st_ino == inode
    installed.write_text("local edit")
    with pytest.raises(ValueError, match="unmanaged or modified"):
        t3.sync_workflows(root, base, "fixture", projects, directory=base / "workflows", check=False)
    assert installed.read_text() == "local edit"
    assert unrelated.read_text() == "personal"


def test_workflow_eligibility_checks_registered_project_and_its_checkout(workflow_setup):
    root, selected, app, linked, base, client, project = workflow_setup
    infra = selected / "projects/infra"
    other = client.add_project(infra)
    assert t3.workflow_eligibility(root, base, client, "development", project, linked, None, []) == {
        "checkout": str(linked), "worktree": str(linked),
    }
    with pytest.raises(t3.T3Error, match="does not select workflow"):
        t3.workflow_eligibility(root, base, client, "development", other, infra, None, [])
    with pytest.raises(t3.T3Error, match="registered project"):
        t3.workflow_eligibility(root, base, client, "development", other, linked, None, [])


@pytest.mark.parametrize(("inventory", "message"), [(set(), "missing"), (None, "unverifiable")])
def test_workflow_checks_required_plugin_on_selected_provider(workflow_setup, monkeypatch, inventory, message):
    root, selected, _, linked, base, client, project = workflow_setup
    with (selected / "workspace.yml").open("a") as config:
        config.write("required_plugins: [superpowers]\n")

    def plugins(t3_base, instance, cwd, project_id):
        assert (t3_base, instance, cwd, project_id) == (base, "selected-provider", linked, project)
        return inventory

    monkeypatch.setattr(t3, "provider_plugins", plugins)
    with pytest.raises(t3.T3Error, match=f"{message}.*superpowers"):
        t3.workflow_eligibility(
            root, base, client, "development", project, linked, "selected-provider", [],
        )


def test_workflow_rejects_requested_role_with_missing_preload(workflow_setup, monkeypatch):
    from dataclasses import replace

    root, _, _, linked, base, client, project = workflow_setup
    agent, = workspace.load_agents()
    monkeypatch.setattr(workspace, "load_agents", lambda: [replace(agent, preload_skills=("unselected",))])
    with pytest.raises(t3.T3Error, match="helper requires preload skills: unselected"):
        t3.workflow_eligibility(root, base, client, "development", project, linked, None, ["helper"])


@pytest.mark.parametrize(("instance", "folder"), [
    ("codex", ".agents"), ("claudeAgent", ".claude"),
])
@pytest.mark.parametrize("discovery", ["checkout", "workspace"])
def test_workflow_requires_the_selected_providers_canonical_preload(
    workflow_setup, monkeypatch, instance, folder, discovery,
):
    from dataclasses import replace

    root, selected, _, linked, base, client, project = workflow_setup
    config = selected / "workspace.yml"
    config.write_text(f"discovery: {discovery}\n" + config.read_text())
    agent, = workspace.load_agents()
    monkeypatch.setattr(workspace, "load_agents", lambda: [replace(
        agent, preload_skills=("demo",), codex={"model": "gpt-6-luna"}, claude={"model": "sonnet"},
    )])
    assert workspace.sync_main([]) == 0
    link = (selected if discovery == "workspace" else linked) / folder / "skills/demo"
    loaded = []
    monkeypatch.setattr(t3, "read_agent_body", lambda agent: loaded.append(agent) or "Synthetic role.")
    canonical = link.readlink()
    link.unlink()
    with pytest.raises(t3.T3Error, match="requires .* preload demo"):
        t3.workflow_eligibility(root, base, client, "development", project, linked, instance, ["helper"])
    unrelated = root.parent / "unrelated-skill"
    unrelated.mkdir()
    (unrelated / "SKILL.md").touch()
    link.symlink_to(unrelated)
    with pytest.raises(t3.T3Error, match="requires .* preload demo"):
        t3.workflow_eligibility(root, base, client, "development", project, linked, instance, ["helper"])
    assert loaded == []

    link.unlink()
    link.symlink_to(canonical)
    facts = t3.workflow_eligibility(root, base, client, "development", project, linked, instance, ["helper"])
    assert str(link / "SKILL.md") in facts["helper"]


@pytest.mark.parametrize(("driver", "instance", "fixed", "option"), [
    ("codex", None, "gpt-6.3-astra", "reasoningEffort"),
    ("claudeAgent", "primary", "fable", "effort"),
])
def test_workflow_uses_provider_specific_fixed_models(
    workflow_setup, monkeypatch, driver, instance, fixed, option,
):
    from dataclasses import replace

    root, _, _, linked, base, client, project = workflow_setup
    settings = base / "userdata/settings.json"
    settings.parent.mkdir()
    settings.write_text(json.dumps({"providerInstances": {
        "primary": {"driver": driver},
        "review": {"driver": "codex"},
        "unsupported": {"driver": "other"},
    }}))
    client.projects[0]["defaultModelSelection"] = {"instanceId": "primary"}
    agent, = workspace.load_agents()
    monkeypatch.setattr(workspace, "load_agents", lambda: [replace(
        agent, codex={"model": "gpt-6.3-astra", "model_reasoning_effort": "high"},
        claude={"model": "fable", "effort": "high"},
    )])
    monkeypatch.setattr(t3, "read_agent_body", lambda _: "Synthetic instructions.")
    model = "gpt-6-luna" if driver == "codex" else "sonnet"
    facts = t3.workflow_eligibility(
        root, base, client, "development", project, linked, instance, ["helper"],
        model=model, branch_review_instance="review",
        branch_review_model="gpt-6.2-sol", branch_review_effort="medium",
    )
    assert facts["driver"] == driver
    assert facts["instance"] == "primary"
    assert facts["helper"] == "Synthetic instructions."
    assert json.loads(facts["models"]) == {
        "helper": {"instanceId": "primary", "model": fixed,
                   "options": [{"id": option, "value": "high"}]},
        "workflowOverride": {"instanceId": "primary", "model": model},
        "branch-reviewer": {"instanceId": "review", "model": "gpt-6.2-sol",
                            "options": [{"id": "reasoningEffort", "value": "medium"}]},
    }
    with pytest.raises(t3.T3Error, match="unsupported or unverifiable workflow provider"):
        t3.workflow_eligibility(root, base, client, "development", project, linked,
                                "unsupported", ["helper"])
    with pytest.raises(t3.T3Error, match="unsupported model or effort"):
        t3.workflow_eligibility(root, base, client, "development", project, linked, instance,
                                ["helper"], branch_review_instance="review",
                                branch_review_model="fable")


def test_workflow_deselection_preserves_unfinished_definitions(workflow_setup):
    root, _, app, _, base, _, _ = workflow_setup
    selected = {app: {"workflows": ["development"]}}
    assert t3.sync_workflows(root, base, "fixture", selected, directory=base / "workflows", check=False) == 0
    installed = base / "workflows/development.ts"
    active = True

    def runs(tool, args):
        assert tool == "t3_workflow"
        if args["status"] != "paused":
            return {"runs": [], "more": False}
        if "before" not in args:
            return {"runs": [{"workflow": "unrelated", "runId": "cursor"}], "more": True}
        assert args["before"] == "cursor"
        return {"runs": [{"workflow": "development", "runId": "old"}] if active else [], "more": False}

    assert t3.sync_workflows(root, base, "fixture", {}, directory=base / "workflows", check=False, call=runs) == 0
    assert installed.exists()
    active = False
    assert t3.sync_workflows(root, base, "fixture", {}, directory=base / "workflows", check=True, call=runs) == 1
    assert installed.exists()
    assert t3.sync_workflows(root, base, "fixture", {}, directory=base / "workflows", check=False, call=runs) == 0
    assert not installed.exists()


def test_provider_plugin_inventory_uses_selected_cli_and_checkout(tmp_path):
    base = tmp_path / "t3"
    settings = base / "userdata/settings.json"
    settings.parent.mkdir(parents=True)
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    plugin_home = tmp_path / "provider with spaces"
    plugin_home.mkdir()
    cli = tmp_path / "provider fixture"
    cli.write_text(
        '#!/bin/sh\n'
        '[ "$*" = "plugin list --json" ] || exit 1\n'
        f'[ "$CLAUDE_CONFIG_DIR" = "{plugin_home}" ] || exit 1\n'
        f'[ "$PWD" = "{checkout}" ] || exit 1\n'
        "echo '[{\"id\": \"superpowers@fixture\", \"enabled\": true},"
        "{\"id\": \"disabled@fixture\", \"enabled\": false}]'\n"
    )
    cli.chmod(0o700)
    settings.write_text(json.dumps({"providerInstances": {
        "selected": {"driver": "claudeAgent", "config": {"binaryPath": str(cli), "homePath": str(plugin_home)}},
        "other": {"driver": "claudeAgent", "config": {"binaryPath": "/usr/bin/false"}},
    }}))
    assert t3.provider_plugins(base, "selected", checkout, "fixture") == {"superpowers@fixture"}
    assert t3.provider_plugins(base, "other", checkout, "fixture") is None


def test_codex_inventory_reads_config_overrides_for_selected_instance(tmp_path, monkeypatch):
    settings = tmp_path / "userdata/settings.json"
    settings.parent.mkdir()
    cli = tmp_path / "codex"
    monkeypatch.setenv("T3CODE_CODEX_LAUNCH_ARGS", "-c 'plugins.fixture.enabled=true'")
    cli.write_text(
        '#!/bin/sh\n'
        '[ "$*" = "plugin list --json -c plugins.fixture.enabled=true" ] || exit 1\n'
        "echo '{\"installed\": [{\"pluginId\": \"fixture@local\", \"enabled\": true}]}'\n"
    )
    cli.chmod(0o700)
    settings.write_text(json.dumps({"providerInstances": {
        "codex": {"driver": "codex", "config": {"binaryPath": str(cli), "launchArgs": "--disable plugins"}},
    }}))
    assert t3.provider_plugins(tmp_path, "codex", tmp_path, "fixture") == {"fixture@local"}


@pytest.mark.parametrize(("review_plugins", "failure"), [(set(), "missing"), (None, "unverifiable")])
def test_workflow_rejects_mixed_providers_if_branch_review_plugins_fail(
    workflow_setup, monkeypatch, review_plugins, failure
):
    root, selected, _, linked, base, client, project = workflow_setup
    with (selected / "workspace.yml").open("a") as config:
        config.write("required_plugins: [superpowers]\n")
    client.projects[0]["defaultModelSelection"] = {"instanceId": "primary", "model": "sonnet"}
    checked = []

    def plugins(t3_base, instance, cwd, project_id):
        assert (t3_base, cwd, project_id) == (base, linked, project)
        checked.append(instance)
        return {"superpowers@fixture"} if instance == "primary" else review_plugins

    monkeypatch.setattr(t3, "provider_plugins", plugins)
    with pytest.raises(t3.T3Error, match=f"{failure}.*superpowers.*branch-review"):
        t3.workflow_eligibility(root, base, client, "development", project, linked, None, [],
                                branch_review_instance="branch-review")
    assert checked == ["primary", "branch-review"]


def workflow_connection(root, monkeypatch, *, read_token=True):
    connection = root.parent / "connection.json"
    config = {"url": "http://127.0.0.1:1234/mcp", "environmentId": "fixture",
              "accessToken": "fixture-mcp-token"}
    if read_token:
        config["workflowReadToken"] = "fixture-workflow-token"
    connection.write_text(json.dumps(config))
    connection.chmod(0o600)
    monkeypatch.setenv(t3.CONNECTION_FILE, str(connection))


def test_workflow_sync_uses_server_directory_without_shell_override(workflow_setup, monkeypatch):
    root, _, _, _, base, client, _ = workflow_setup
    watched = base.parent / "custom workflow files"
    watched.mkdir()
    workflow_connection(root, monkeypatch)
    monkeypatch.setenv("T3CODE_HOME", str(base))
    monkeypatch.delenv("T3CODE_WORKFLOWS", raising=False)
    monkeypatch.setattr(t3, "with_client", lambda root, action: action("fixture", client))

    def location(endpoint, token):
        assert (endpoint, token) == ("http://127.0.0.1:1234/mcp", "fixture-workflow-token")
        return {"directory": str(watched), "single": False}

    monkeypatch.setattr(t3, "read_workflow_definitions", location, raising=False)
    assert workspace.sync_main(["t3", "--check"]) == 1
    installed = watched / "development.ts"
    assert not installed.exists()
    assert workspace.sync_main(["t3"]) == 0
    assert installed.is_file()
    assert not (base / "workflows").exists()
    monkeypatch.setenv("T3CODE_WORKFLOWS", str(base / "wrong"))
    assert workspace.sync_main(["t3", "--check"]) == 0
    installed.write_text("external edit")
    assert workspace.sync_main(["t3"]) == 2
    assert installed.read_text() == "external edit"


def test_workflow_sync_rejects_server_single_file_mode(workflow_setup, monkeypatch, capsys):
    root, _, _, _, base, client, _ = workflow_setup
    single = base.parent / "existing.ts"
    single.write_text("external definition")
    workflow_connection(root, monkeypatch)
    monkeypatch.setenv("T3CODE_HOME", str(base))
    monkeypatch.delenv("T3CODE_WORKFLOWS", raising=False)
    monkeypatch.setattr(t3, "with_client", lambda root, action: action("fixture", client))
    monkeypatch.setattr(t3, "read_workflow_definitions",
                        lambda *args: {"directory": str(single.parent), "single": True}, raising=False)
    for options in (["--check"], []):
        assert workspace.sync_main(["t3", *options]) == 2
        assert "single-file workflow" in capsys.readouterr().err
    assert single.read_text() == "external definition"
    assert not (base / "workflows").exists()


def test_workflow_sync_fails_closed_when_server_directory_cannot_be_read(workflow_setup, monkeypatch, capsys):
    root, _, _, _, base, client, _ = workflow_setup
    workflow_connection(root, monkeypatch, read_token=False)
    monkeypatch.setenv("T3CODE_HOME", str(base))
    fallback = base / "workflows"
    fallback.mkdir()
    monkeypatch.setenv("T3CODE_WORKFLOWS", str(fallback))
    monkeypatch.setattr(t3, "with_client", lambda root, action: action("fixture", client))
    for options in (["--check"], []):
        assert workspace.sync_main(["t3", *options]) == 2
        assert "workflowReadToken" in capsys.readouterr().err
    assert list(fallback.iterdir()) == []


def test_custom_workflow_deselection_requires_credentials_until_cleanup(
    workflow_setup, monkeypatch, capsys
):
    root, selected, _, _, base, client, _ = workflow_setup
    watched = base.parent / "custom workflow files"
    watched.mkdir()
    workflow_connection(root, monkeypatch)
    monkeypatch.setenv("T3CODE_HOME", str(base))
    monkeypatch.setattr(t3, "read_workflow_definitions",
                        lambda *args: {"directory": str(watched), "single": False})
    unfinished = True

    def call(tool, args):
        if tool == "t3_workflow":
            runs = [{"workflow": "development"}] if unfinished and args["status"] == "paused" else []
            return {"runs": runs, "more": False}
        return client(tool, args)

    monkeypatch.setattr(t3, "with_client", lambda root, action: action("fixture", call))
    assert workspace.sync_main(["t3"]) == 0
    installed = watched / "development.ts"
    assert installed.is_file()

    (selected / "workspace.yml").write_text("skills: [demo]\n")
    workflow_connection(root, monkeypatch, read_token=False)
    for options in (["--check"], []):
        assert workspace.sync_main(["t3", *options]) == 2
        assert "workflowReadToken" in capsys.readouterr().err
        assert installed.is_file()

    workflow_connection(root, monkeypatch)
    assert workspace.sync_main(["t3"]) == 0
    assert installed.is_file()
    workflow_connection(root, monkeypatch, read_token=False)
    assert workspace.sync_main(["t3", "--check"]) == 2

    unfinished = False
    workflow_connection(root, monkeypatch)
    assert workspace.sync_main(["t3", "--check"]) == 1
    assert installed.is_file()
    assert workspace.sync_main(["t3"]) == 0
    assert not installed.exists()
    workflow_connection(root, monkeypatch, read_token=False)
    assert workspace.sync_main(["t3", "--check"]) == 0


def test_legacy_custom_workflow_cannot_be_skipped_without_a_read_token(
    workflow_setup, monkeypatch, capsys
):
    root, selected, app, _, base, client, _ = workflow_setup
    watched = base.parent / "legacy workflow files"
    watched.mkdir()
    monkeypatch.setenv("T3CODE_HOME", str(base))
    workflow_connection(root, monkeypatch, read_token=False)
    projects = {app: {"workflows": ["development"]}}
    assert t3.sync_workflows(root, base, "fixture", projects, directory=watched, check=False) == 0
    installed = watched / "development.ts"
    locations = t3.workflow_locations(base, "fixture")
    next(locations.iterdir()).unlink()
    verified = locations.with_suffix(".verified")
    (selected / "workspace.yml").write_text("skills: [demo]\n")

    def call(tool, args):
        if tool == "t3_workflow":
            return {"runs": [], "more": False}
        return client(tool, args)

    monkeypatch.setattr(t3, "with_client", lambda root, action: action("fixture", call))
    for options in (["--check"], []):
        assert workspace.sync_main(["t3", *options]) == 2
        assert "workflowReadToken" in capsys.readouterr().err
        assert installed.is_file()
        assert not verified.exists()

    workflow_connection(root, monkeypatch)
    monkeypatch.setattr(t3, "read_workflow_definitions",
                        lambda *args: {"directory": str(watched), "single": False})
    assert workspace.sync_main(["t3", "--check"]) == 1
    assert installed.is_file()
    assert not verified.exists()
    assert workspace.sync_main(["t3"]) == 0
    assert not installed.exists()
    workflow_connection(root, monkeypatch, read_token=False)
    assert workspace.sync_main(["t3", "--check"]) == 0


@pytest.mark.parametrize("old_location", ["custom", "default", "home"])
def test_workflow_deselection_cleans_previous_server_directory(
    workflow_setup, monkeypatch, capsys, old_location
):
    root, selected, _, _, base, client, _ = workflow_setup
    previous = {"custom": base.parent / "previous workflows",
                "default": base / "workflows", "home": base}[old_location]
    current = base.parent / "current workflows"
    previous.mkdir(exist_ok=True)
    current.mkdir()
    watched = previous
    unfinished = True
    monkeypatch.setenv("T3CODE_HOME", str(base))
    workflow_connection(root, monkeypatch)
    monkeypatch.setattr(t3, "read_workflow_definitions",
                        lambda *args: {"directory": str(watched), "single": False})

    def call(tool, args):
        if tool == "t3_workflow":
            runs = [{"workflow": "development"}] if unfinished and args["status"] == "paused" else []
            return {"runs": runs, "more": False}
        return client(tool, args)

    monkeypatch.setattr(t3, "with_client", lambda root, action: action("fixture", call))
    assert workspace.sync_main(["t3"]) == 0
    installed = previous / "development.ts"
    original = installed.read_bytes()
    receipt_root = base if old_location == "default" else previous
    receipt = receipt_root / ".ai-skills" / f"{t3.digest('fixture')}.json"
    locations = t3.workflow_locations(base, "fixture")
    if old_location == "default":
        next(locations.iterdir()).unlink()
    unrelated = previous / "external.ts"
    unrelated.write_text("external definition")

    watched = current
    (selected / "workspace.yml").write_text("skills: [demo]\n")
    assert workspace.sync_main(["t3"]) == 0
    assert installed.read_bytes() == original
    assert receipt.is_file()

    unfinished = False
    assert workspace.sync_main(["t3", "--check"]) == 1
    assert installed.read_bytes() == original
    installed.write_text("external edit")
    for options in (["--check"], []):
        assert workspace.sync_main(["t3", *options]) == 2
        assert "unmanaged or modified installation" in capsys.readouterr().err
        assert receipt.is_file()
        assert installed.read_text() == "external edit"
    installed.write_bytes(original)

    assert workspace.sync_main(["t3"]) == 0
    assert not installed.exists()
    assert not receipt.exists()
    assert not locations.exists() or list(locations.iterdir()) == []
    assert unrelated.read_text() == "external definition"
    assert list(current.iterdir()) == []
    workflow_connection(root, monkeypatch, read_token=False)
    assert workspace.sync_main(["t3", "--check"]) == 0
    assert workspace.sync_main(["t3"]) == 0


@pytest.mark.parametrize("old_default", [False, True])
def test_workflow_sync_prunes_marker_for_removed_former_directory(
    workflow_setup, monkeypatch, capsys, old_default
):
    root, selected, _, _, base, client, _ = workflow_setup
    previous = base / "workflows" if old_default else base.parent / "previous workflows"
    current = base.parent / "current workflows"
    previous.mkdir()
    current.mkdir()
    watched = previous
    monkeypatch.setenv("T3CODE_HOME", str(base))
    workflow_connection(root, monkeypatch)
    monkeypatch.setattr(t3, "read_workflow_definitions",
                        lambda *args: {"directory": str(watched), "single": False})

    def call(tool, args):
        if tool == "t3_workflow":
            return {"runs": [], "more": False}
        return client(tool, args)

    monkeypatch.setattr(t3, "with_client", lambda root, action: action("fixture", call))
    selection = (selected / "workspace.yml").read_text()
    assert workspace.sync_main(["t3"]) == 0
    assert (previous / "development.ts").is_file()
    locations = t3.workflow_locations(base, "fixture")
    previous_marker, = locations.iterdir()
    shutil.rmtree(previous)

    (selected / "workspace.yml").write_text("skills: [demo]\n")
    assert workspace.sync_main([]) == 0
    workflow_connection(root, monkeypatch, read_token=False)
    for options in (["--check"], []):
        assert workspace.sync_main(["t3", *options]) == 2
        assert "workflowReadToken" in capsys.readouterr().err
        assert previous_marker.is_file()

    workflow_connection(root, monkeypatch)
    assert workspace.sync_main(["t3"]) == 2
    assert "T3 did not report an accessible absolute workflow directory" in capsys.readouterr().err
    assert previous_marker.is_file()

    watched = current
    previous.symlink_to(current)
    assert workspace.sync_main(["t3"]) == 2
    assert "recorded workflow directory is inaccessible or changed" in capsys.readouterr().err
    assert previous.is_symlink()
    assert previous_marker.is_file()
    previous.unlink()

    assert workspace.sync_main(["t3", "--check"]) == 1
    assert previous_marker.is_file()
    assert not list(current.iterdir())
    (selected / "workspace.yml").write_text(selection)
    assert workspace.sync_main(["t3"]) == 0
    assert (current / "development.ts").is_file()
    assert not previous.exists()
    assert not previous_marker.exists()
    assert workspace.sync_main(["t3", "--check"]) == 0

    (selected / "workspace.yml").write_text("skills: [demo]\n")
    assert workspace.sync_main(["t3"]) == 0
    assert not (current / "development.ts").exists()
    assert not list(locations.iterdir())
    workflow_connection(root, monkeypatch, read_token=False)
    assert workspace.sync_main(["t3", "--check"]) == 0


def test_workflow_sync_moves_between_home_and_default_with_shared_receipt(
    workflow_setup, monkeypatch, capsys
):
    root, _, _, _, base, client, _ = workflow_setup
    default = base / "workflows"
    default.mkdir()
    watched = base
    unfinished = True
    monkeypatch.setenv("T3CODE_HOME", str(base))
    workflow_connection(root, monkeypatch)
    monkeypatch.setattr(t3, "read_workflow_definitions",
                        lambda *args: {"directory": str(watched), "single": False})

    def call(tool, args):
        if tool == "t3_workflow":
            runs = [{"workflow": "development"}] if unfinished and args["status"] == "paused" else []
            return {"runs": runs, "more": False}
        return client(tool, args)

    monkeypatch.setattr(t3, "with_client", lambda root, action: action("fixture", call))
    assert workspace.sync_main(["t3"]) == 0
    assert workspace.sync_main(["t3", "--check"]) == 0
    watched = default
    for options in (["--check"], []):
        assert workspace.sync_main(["t3", *options]) == 2
        assert "unfinished workflows still use the shared ownership receipt" in capsys.readouterr().err
        assert (base / "development.ts").is_file()
        assert not (default / "development.ts").exists()

    unfinished = False
    assert workspace.sync_main(["t3", "--check"]) == 1
    assert (base / "development.ts").is_file()
    assert workspace.sync_main(["t3"]) == 0
    assert not (base / "development.ts").exists()
    assert (default / "development.ts").is_file()
    assert workspace.sync_main(["t3", "--check"]) == 0


def test_custom_workflow_tracking_survives_failed_publication(workflow_setup, monkeypatch):
    root, _, app, _, base, _, _ = workflow_setup
    watched = base.parent / "custom workflow files"
    watched.mkdir()
    selected = {app: {"workflows": ["development"]}}
    original_apply = t3.apply_install

    def fail_publication(installation_root, changes):
        if installation_root == watched:
            raise OSError("fixture publication failure")
        original_apply(installation_root, changes)

    with monkeypatch.context() as patch:
        patch.setattr(t3, "apply_install", fail_publication)
        with pytest.raises(OSError, match="fixture publication failure"):
            t3.sync_workflows(root, base, "fixture", selected, directory=watched, check=False)

    assert not (watched / "development.ts").exists()
    locations = t3.workflow_locations(base, "fixture")
    assert len(list(locations.iterdir())) == 1
    assert t3.sync_workflows(root, base, "fixture", {}, directory=watched, check=True) == 1
    assert t3.sync_workflows(root, base, "fixture", {}, directory=watched, check=False) == 0
    assert list(locations.iterdir()) == []


def test_unborn_clone_stays_local_until_first_commit(workflow_setup, monkeypatch):
    from tests.test_workspace_sync import git

    root, selected, _, _, base, client, _ = workflow_setup
    clone = selected / "projects/unborn"
    clone.mkdir()
    git(clone, "init")
    (selected / "workspace.yml").write_text(
        "skills: [demo]\nprojects:\n"
        "  unborn: {workflows: [development], mcps: {demo: {command: demo}}}\n"
    )
    watched = base / "workflows"
    watched.mkdir()
    monkeypatch.setenv("T3CODE_HOME", str(base))
    workflow_connection(root, monkeypatch)
    monkeypatch.setattr(t3, "read_workflow_definitions",
                        lambda *args: {"directory": str(watched), "single": False})
    monkeypatch.setattr(t3, "with_client", lambda root, action: action("fixture", client))
    assert workspace.sync_main(["t3"]) == 0
    assert (clone / SKILL).is_symlink()
    assert not (watched / "development.ts").exists()
    assert all(project["workspaceRoot"] != str(clone) for project in client.projects)

    prior_registration = FakeT3()
    project = prior_registration.add_project(clone)
    with pytest.raises(t3.T3Error, match="must have a HEAD commit"):
        t3.workflow_eligibility(root, base, prior_registration, "development", project, clone, None, [])

    git(clone, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
        "commit", "--allow-empty", "-m", "First commit")
    assert workspace.sync_main(["t3"]) == 1
    assert (watched / "development.ts").is_file()
    assert sum(project["workspaceRoot"] == str(clone) for project in client.projects) == 1
    assert t3.workflow_eligibility(root, base, prior_registration, "development", project,
                                   clone, None, [])["checkout"] == str(clone)


@pytest.mark.parametrize("check", [False, True])
@pytest.mark.parametrize("redirect", ["default", "custom-parent"])
def test_workflow_sync_refuses_symlinked_directory(
    workflow_setup, monkeypatch, capsys, check, redirect,
):
    root, _, _, _, base, client, _ = workflow_setup
    target = root.parent / "unrelated"
    target.mkdir()
    original = target / "keep.ts"
    original.write_text("unchanged")
    if redirect == "default":
        reported = base / "workflows"
        reported.symlink_to(target, target_is_directory=True)
    else:
        external = root.parent / "through-link"
        external.symlink_to(root.parent, target_is_directory=True)
        reported = external / target.name
    monkeypatch.setenv("T3CODE_HOME", str(base))
    workflow_connection(root, monkeypatch)
    monkeypatch.setattr(t3, "read_workflow_definitions",
                        lambda *args: {"directory": str(reported), "single": False})
    projects = {}
    workspace.plan_repositories(root, projects)
    assert t3.sync_environment(root, projects, "fixture", client, check=check) == 2
    assert "directory is a symlink" in capsys.readouterr().err
    assert list(target.iterdir()) == [original]
    assert original.read_text() == "unchanged"


def test_codex_timeout_checks_installed_curated_marketplace(tmp_path, monkeypatch):
    import subprocess

    commands = []

    def inventory(args, **kwargs):
        commands.append(args)
        if len(commands) == 1:
            raise subprocess.TimeoutExpired(args, kwargs["timeout"])
        return subprocess.CompletedProcess(args, 0, json.dumps({"installed": [
            {"pluginId": "superpowers@openai-curated", "enabled": True},
            {"pluginId": "off@openai-curated", "enabled": False},
        ]}))

    monkeypatch.setattr(subprocess, "run", inventory)
    assert t3.provider_plugins(tmp_path, "codex", tmp_path, "fixture") == {"superpowers@openai-curated"}
    assert commands[1] == [*commands[0], "--marketplace", "openai-curated"]


def test_codex_families_use_selected_provider_catalog_once(workflow_setup, monkeypatch):
    from dataclasses import replace

    root, _, _, linked, base, client, project = workflow_setup
    monkeypatch.delenv("T3CODE_CODEX_LAUNCH_ARGS", raising=False)
    cli = base / "codex"
    cli.write_text("""#!/bin/sh
set -eu
test "$*" = "debug models --disable plugins"
test "$PWD" = "$EXPECTED_CHECKOUT"
echo called >> "$CODEX_HOME/calls"
echo '{"models":[
  {"slug":"gpt-6.9-sol","visibility":"list"},
  {"slug":"gpt-6.10-sol","visibility":"list"},
  {"slug":"gpt-7-sol","visibility":"hide"},
  {"slug":"gpt-8-sol-preview","visibility":"list"},
  {"slug":"gpt-7-astra","visibility":"list"}
]}'
""")
    cli.chmod(0o755)
    monkeypatch.setenv("EXPECTED_CHECKOUT", str(linked))
    settings = base / "userdata/settings.json"
    settings.parent.mkdir()
    settings.write_text(json.dumps({"providerInstances": {
        "primary": {"driver": "codex", "config": {
            "binaryPath": str(cli), "homePath": str(base), "launchArgs": "--disable plugins",
        }},
    }}))
    agent, = workspace.load_agents()
    monkeypatch.setattr(workspace, "load_agents", lambda: [replace(agent, codex={"model": "sol"})])
    monkeypatch.setattr(t3, "read_agent_body", lambda _: "Synthetic instructions.")
    args = (root, base, client, "development", project, linked, "primary", ["helper"])
    facts = t3.workflow_eligibility(*args, codex_families=("sol", "astra"))
    assert json.loads(facts["models"])["helper"]["model"] == "gpt-6.10-sol"
    assert json.loads(facts["codexFamilies"]) == {"sol": "gpt-6.10-sol", "astra": "gpt-7-astra"}
    assert (base / "calls").read_text() == "called\n"
    with pytest.raises(t3.T3Error, match="No visible Codex model for family luna"):
        t3.workflow_eligibility(*args, model="luna")
