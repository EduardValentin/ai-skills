from __future__ import annotations

import os
import subprocess
import tomllib
from pathlib import Path

import pytest
import yaml

from scripts import sync_native_agents
from scripts.ai_skills_lib.checkouts import discover_checkouts
from scripts.ai_skills_lib.install import plan_native_install


def git(path: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(path), "-c", "core.hooksPath=/dev/null", *args],
        check=True,
        text=True,
        capture_output=True,
    ).stdout


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    home = root / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CODEX_HOME", str(home / ".codex"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home / ".claude"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    outer = root / "outer repo"
    outer.mkdir()
    monkeypatch.setenv("AI_SKILLS_REPO", str(outer))
    git(outer, "init")
    git(outer, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
        "commit", "--allow-empty", "-m", "Seed fixture")
    workspace = outer / "workspaces" / "test workspace"
    (workspace / "projects").mkdir(parents=True)
    (workspace / "worktrees").mkdir()
    return workspace


def clone(workspace: Path, name: str) -> Path:
    git(workspace, "clone", "--local", str(workspace.parents[1]), f"projects/{name}")
    return workspace / "projects" / name


def add_worktree(repo: Path, path: Path) -> Path:
    git(repo, "worktree", "add", "--detach", str(path))
    return path


def test_discovers_only_clones_and_their_designated_linked_checkouts(workspace):
    app = clone(workspace, "app with spaces")
    infra = clone(workspace, "infra")
    managed = add_worktree(app, workspace / "worktrees" / app.name / "fix with spaces")
    infra_task = add_worktree(infra, workspace / "worktrees" / infra.name / "infra task")
    outside = add_worktree(app, workspace.parents[2] / "unrelated checkout")
    add_worktree(infra, managed.parent / "wrong project registry")
    add_worktree(app, managed.parent / "nested" / "too deep")
    add_worktree(app, workspace / "projects" / "linked checkout")
    (managed.parent / "redirected task").symlink_to(outside, target_is_directory=True)
    outside_clone = outside.with_name("unrelated clone")
    git(workspace, "clone", "--local", str(app), str(outside_clone))
    (workspace / "projects" / "redirected project").symlink_to(
        outside_clone, target_is_directory=True
    )
    (workspace / "projects" / "plain folder").mkdir()
    git(workspace, "clone", "--local", str(app), "projects/plain folder/nested clone")

    projects = discover_checkouts(workspace)

    assert set(projects) == {app.name, infra.name}
    assert "missing project" not in projects
    assert projects[app.name].clone == app
    assert projects[app.name].worktrees == (managed,)
    assert projects[app.name].exclude == app / ".git" / "info" / "exclude"
    assert projects[infra.name].clone == infra
    assert projects[infra.name].worktrees == (infra_task,)
    assert projects[infra.name].exclude == infra / ".git" / "info" / "exclude"
    assert Path(git(managed, "rev-parse", "--path-format=absolute", "--git-path",
                    "info/exclude").rstrip("\n")) == projects[app.name].exclude


def test_skips_workspace_without_a_projects_directory(workspace):
    (workspace / "projects").rmdir()

    assert discover_checkouts(workspace) == {}


def test_does_not_follow_redirected_discovery_directories(workspace):
    app = clone(workspace, "app")
    outside = workspace.parents[2] / "external"
    add_worktree(app, outside / "task")
    (workspace / "worktrees" / app.name).symlink_to(outside, target_is_directory=True)

    assert discover_checkouts(workspace)[app.name].worktrees == ()

    (workspace / "projects").rename(outside / "projects")
    (workspace / "projects").symlink_to(outside / "projects", target_is_directory=True)
    assert discover_checkouts(workspace) == {}


def test_skips_registry_entry_replaced_by_an_independent_clone(workspace):
    app = clone(workspace, "app")
    task = add_worktree(app, workspace / "worktrees" / app.name / "task")
    task.rename(task.with_name("moved"))
    git(workspace, "clone", "--local", str(app), str(task))

    assert discover_checkouts(workspace)[app.name].worktrees == ()


def test_skips_registry_entry_replaced_by_another_worktree_of_the_same_clone(workspace):
    app = clone(workspace, "app")
    task = add_worktree(app, workspace / "worktrees" / app.name / "task")
    outside = add_worktree(app, workspace.parents[2] / "external worktree")
    task.rename(task.with_name("moved"))
    outside.rename(task)

    assert discover_checkouts(workspace)[app.name].worktrees == ()


def test_plans_native_files_with_checkout_local_preloads(workspace, monkeypatch):
    clone_path = clone(workspace, "app")
    add_worktree(clone_path, workspace / "worktrees" / clone_path.name / "fix")
    project = discover_checkouts(workspace)[clone_path.name]
    skills = {
        name: workspace.parents[1] / "skills" / "fixture" / name
        for name in ("shared-skill", "codex-skill", "claude-skill")
    }
    for source in skills.values():
        source.mkdir(parents=True)
    agent = sync_native_agents.NativeAgent(
        agent_id="demo",
        source=Path("demo.md"),
        description='A "demo" agent.',
        groups=(),
        preload_skills=("shared-skill",),
        codex={
            "model": "codex-fixture",
            "model_reasoning_effort": "high",
            "preload_skills": ["codex-skill"],
        },
        claude={"model": "claude-fixture", "skills": ["claude-skill"]},
    )
    monkeypatch.setattr(sync_native_agents, "read_agent_body", lambda _: "Synthetic instructions.\n")

    for checkout in (project.clone, *project.worktrees):
        plan = plan_native_install(checkout, skills, [agent])
        assert set(plan.links) == {
            checkout / root / name
            for root in (".agents/skills", ".claude/skills")
            for name in skills
        }
        for destination, target in plan.links.items():
            assert not target.is_absolute()
            assert (destination.parent / target).resolve() == skills[destination.name]
        codex_path = checkout / ".codex/agents/demo.toml"
        claude_path = checkout / ".claude/agents/demo.md"
        assert set(plan.files) == {codex_path, claude_path}
        codex = tomllib.loads(plan.files[codex_path])
        assert codex["name"] == agent.agent_id
        assert codex["description"] == agent.description
        assert codex["model"] == "codex-fixture"
        assert codex["model_reasoning_effort"] == "high"
        assert codex["developer_instructions"] == "Synthetic instructions.\n"
        assert codex["skills"]["config"] == [
            {"path": str(checkout / ".agents/skills" / name / "SKILL.md"), "enabled": True}
            for name in ("shared-skill", "codex-skill")
        ]
        _, frontmatter, body = plan.files[claude_path].split("---\n", 2)
        assert yaml.safe_load(frontmatter) == {
            "name": agent.agent_id,
            "description": agent.description,
            "model": "claude-fixture",
            "skills": ["shared-skill", "claude-skill"],
        }
        assert "Synthetic instructions." in body
        assert not any((checkout / path).exists() for path in (".agents", ".claude", ".codex"))
    assert not list(Path.home().iterdir())

    legacy = tomllib.loads(sync_native_agents.render_codex(agent))
    assert "name" not in legacy
    assert "description" not in legacy
    assert legacy["skills"]["config"][0]["path"] == str(
        Path.home() / ".agents/skills/shared-skill/SKILL.md"
    )


@pytest.mark.parametrize("redirect", [".agents", ".claude/skills", ".codex/agents"])
def test_rejects_redirected_installation_directories(workspace, monkeypatch, redirect):
    app = clone(workspace, "app")
    outside = workspace.parents[2] / "external install"
    outside.mkdir()
    destination = app / redirect
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.symlink_to(outside, target_is_directory=True)
    agent = sync_native_agents.NativeAgent("demo", Path("demo.md"), "Demo.", (), (), {}, {})
    monkeypatch.setattr(sync_native_agents, "read_agent_body", lambda _: "Synthetic instructions.")

    with pytest.raises(ValueError, match="symlink"):
        plan_native_install(app, {"demo": workspace / "fixture skill"}, [agent])

    assert not list(outside.iterdir())
