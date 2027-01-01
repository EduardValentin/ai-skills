import shlex
import sqlite3
import subprocess
from copy import deepcopy

import pytest

from scripts.ai_skills_lib.providers import busy_projects, configure, project_map


def test_active_threads_and_unfinished_workflows_keep_their_project_bindings():
    db = sqlite3.connect(":memory:")
    db.executescript("""
        CREATE TABLE orchestration_v2_projection_threads(thread_id, project_id);
        CREATE TABLE orchestration_v2_projection_runs(thread_id, completed_at);
        CREATE TABLE workflow_runs(run_id, input_json, ended_at);
        CREATE TABLE workflow_steps(thread_id, run_id);
        INSERT INTO orchestration_v2_projection_threads VALUES ('a','running'),('b','child'),('c','done');
        INSERT INTO orchestration_v2_projection_runs VALUES ('a',NULL),('b',1),('c',1);
        INSERT INTO workflow_runs VALUES (1,'{"project":"paused"}',NULL),(2,'{"project":"done"}',1);
        INSERT INTO workflow_steps VALUES ('b',1),('c',2);
    """)
    assert busy_projects(db) == {"running", "child", "paused"}


def test_provider_accounts_and_project_selection(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    (home / ".local/bin").mkdir(parents=True)
    (home / ".codex").mkdir()
    (home / ".codex/config.toml").write_text('model = "test-model"\n')
    for binary in ("claude", "codex"):
        path = home / ".local/bin" / binary
        path.write_text('#!/bin/sh\necho "$HOME" "$@"\n')
        path.chmod(0o700)
    rows = [("outside", str(tmp_path))]
    for group in ("job", "explore", "maintain"):
        workspace = tmp_path / "workspaces" / group
        clone = workspace / "projects/demo"
        (clone / ".git").mkdir(parents=True)
        (workspace / "workspace.yml").write_text("discovery: workspace\n")
        rows.append((group, str(clone)))
    projects = project_map(tmp_path, rows)
    projects["active"] = "job"
    parents = ("codex", "claudeAgent", "claudeAgent_claude_job", "claudeAgent_claude_job_sub")
    settings = {"providerInstances": {p: {"driver": p.split("_")[0]} for p in parents},
                "projectSettingsOverrides": {"active": {"providerInstances": {"codex": {"enabled": True}}}}}
    settings["providerInstances"]["claudeAgent_claude_job_sub"]["config"] = {"homePath": "~/.job-account"}
    names = ("Codex", "Claude Personal", "Claude Yes API", "Claude Yes Sub")
    for key, name in zip(parents[1:], names[1:]):
        settings["providerInstances"][key]["displayName"] = name
    settings["providerInstances"]["cursor"] = {"driver": "cursor"}
    settings["projectSettingsOverrides"]["maintain"] = {
        "defaultModelSelection": {"instanceId": "claudeAgent_claude_job", "model": "sonnet"},
    }
    original = deepcopy(settings)
    with pytest.raises(ValueError, match="deferred"):
        configure(tmp_path, deepcopy(settings), projects, False, {"active"})
    configure(tmp_path, settings, projects, False)
    settings["projectSettingsOverrides"]["active"] = original["projectSettingsOverrides"]["active"]
    snapshot = deepcopy(settings)
    configure(tmp_path, settings, projects, True, {"active"})
    assert snapshot == settings
    assert original["providerInstances"].items() <= settings["providerInstances"].items()
    for project, group in projects.items():
        if project == "active":
            continue
        entry = settings["projectSettingsOverrides"][project]
        enabled = {k for k, v in entry["providerInstances"].items() if v["enabled"]}
        if not group:
            assert not enabled
            continue
        if group == "maintain":
            assert entry["defaultModelSelection"] == {"instanceId": "claudeAgent_aw_maintain_api", "model": "sonnet"}
        else:
            assert entry["defaultModelSelection"]["instanceId"] == "Codex"
        assert "cursor" not in entry["providerInstances"]
        assert len(enabled) == 4
        assert {settings["providerInstances"][key]["displayName"] for key in enabled} == set(names)
        for key in enabled:
            provider = settings["providerInstances"][key]
            config = provider["config"]
            if provider["displayName"] == "Claude Yes Sub":
                assert config["homePath"] == "~/.job-account"
                if group == "job":
                    assert key == "claudeAgent_aw_job"
            else:
                assert "homePath" not in config
            if key == "Codex":
                assert shlex.split(config["launchArgs"]) == ["-c", 'project_root_markers=["workspace.yml"]']
            else:
                output = subprocess.check_output([config["binaryPath"], "-p"], text=True)
                assert output.strip() == f"{home} --add-dir {tmp_path / 'workspaces' / group} -p"

    assert {k for k, v in settings["providerInstances"].items() if v["driver"] == "codex"} == {"codex", "Codex"}
    assert settings["projectSettingsOverrides"]["outside"]["providerInstances"]["Codex"] == {"enabled": False}

    legacy = deepcopy(settings)
    managed = legacy["providerInstances"].pop("Codex")
    for group in ("job", "explore", "maintain"):
        key = f"codex_aw_{group}"
        legacy["providerInstances"][key] = deepcopy(managed)
        entry = legacy["projectSettingsOverrides"][group]
        entry["providerInstances"][key] = entry["providerInstances"].pop("Codex")
        if entry["defaultModelSelection"]["instanceId"] == "Codex":
            entry["defaultModelSelection"]["instanceId"] = key
    with pytest.raises(ValueError, match="deferred"):
        configure(tmp_path, deepcopy(legacy), projects, False, {"explore"})
    configure(tmp_path, legacy, projects, False, {"outside"})
    configure(tmp_path, settings, projects, False)
    assert legacy == settings
